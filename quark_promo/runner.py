"""一轮运行的编排：采集 → 匹配 → 生成 → 投放 → 落库。

单线程串行，一次只允许一个运行在跑。任何单点失败都只记录，不中断整轮。
"""

from __future__ import annotations

import hashlib
import json
import threading
from typing import Callable

from . import repo
from .compliance import clean_item
from .config import CARD_DIR, PUBLIC_DIR, ROOT, Settings
from .models import (
    PUBLISH_FAILED,
    PUBLISH_SUCCESS,
    RUN_FAILED,
    RUN_PARTIAL,
    RUN_SUCCESS,
    RawItem,
    platform_label,
)
from .pipeline.card import render_card
from .pipeline.llm import LLMClient
from .pipeline.matcher import best_match
from .pipeline.writer import write_draft
from .publishers.registry import enabled as enabled_publishers
from .publishers.registry import get as get_publisher
from .sources.registry import collect

_RUN_LOCK = threading.Lock()


class PipelineRunner:
    def __init__(self, settings: Settings, on_finish: Callable[[], None] | None = None) -> None:
        self.settings = settings
        self.on_finish = on_finish

    # ------------------------------------------------------------ 入口

    def run(self, trigger: str = "manual") -> tuple[int, bool]:
        """返回 (run_id, 是否复用已有运行)。不阻塞调用方时由上层放线程里跑。"""
        existing = repo.find_running_run()
        if existing:
            return int(existing["id"]), True
        run_id = repo.create_run(trigger)
        with _RUN_LOCK:
            try:
                self._execute(run_id)
            except Exception as exc:  # 兜底，避免线程静默死掉
                repo.add_event(run_id, "error", "run", f"运行异常：{exc}")
                repo.finish_run(run_id, RUN_FAILED, note=str(exc)[:400])
        if self.on_finish:
            self.on_finish()
        return run_id, False

    # ------------------------------------------------------------ 主流程

    def _execute(self, run_id: int) -> None:
        settings = self.settings
        event = lambda level, stage, msg: repo.add_event(run_id, level, stage, msg)

        event("info", "run", "开始运行")
        resources = repo.list_resources(active_only=True)
        if not resources:
            event("error", "resources", "资源库为空，请先添加至少一条夸克分享链接")
            repo.finish_run(run_id, RUN_FAILED, note="资源库为空")
            return
        event("info", "resources", f"加载 {len(resources)} 条启用资源")

        items = self._collect(run_id, event)
        if not items:
            published, failed = self._publish(run_id, [], resources, event)
            repo.finish_run(
                run_id,
                RUN_SUCCESS if not failed else RUN_PARTIAL,
                published=published,
                failed=failed,
                note="本轮没有可用的新素材",
            )
            return

        matched = self._match(run_id, items, resources, event)
        if not matched:
            published, failed = self._publish(run_id, [], resources, event)
            repo.finish_run(
                run_id,
                RUN_SUCCESS if not failed else RUN_PARTIAL,
                candidates=len(items),
                published=published,
                failed=failed,
                note="素材与资源无匹配",
            )
            return

        drafts = self._generate(run_id, matched, event)
        published, failed = self._publish(run_id, drafts, resources, event)

        status = RUN_SUCCESS
        if failed and published:
            status = RUN_PARTIAL
        elif failed and not published:
            status = RUN_FAILED
        repo.finish_run(
            run_id,
            status,
            candidates=len(items),
            matched=len(matched),
            drafts=len(drafts),
            published=published,
            failed=failed,
            note="" if status == RUN_SUCCESS else f"{failed} 个投放失败",
        )
        event("info", "run", f"运行结束：草稿 {len(drafts)}，成功投放 {published}，失败 {failed}")

    # ------------------------------------------------------------ 采集

    def _collect(self, run_id: int, event) -> list[RawItem]:
        try:
            raw = collect(self.settings, lambda level, stage, msg: repo.add_event(run_id, level, stage, msg))
        except Exception as exc:
            event("error", "collect", f"采集整体失败：{exc}")
            return []

        cfg = self.settings.get("compliance", default={}) or {}
        seen: set[str] = set()
        cleaned: list[RawItem] = []
        for item in raw:
            if item.url in seen:
                continue
            item = clean_item(item, cfg)
            if item is None:
                continue
            if repo.candidate_exists(item.source, item.url):
                continue
            seen.add(item.url)
            cleaned.append(item)

        limit = max(1, int(self.settings.get("limits", "max_candidates", default=6) or 6)) * 3
        event("info", "collect", f"采集可用素材 {len(cleaned)} 条，取前 {min(len(cleaned), limit)} 条")
        return cleaned[:limit]

    # ------------------------------------------------------------ 匹配

    def _match(self, run_id: int, items: list[RawItem], resources: list[dict], event) -> list[dict]:
        min_score = float(self.settings.get("limits", "min_score", default=0.34) or 0.34)
        max_candidates = max(1, int(self.settings.get("limits", "max_candidates", default=6) or 6))
        fallback_id = self.settings.get("default_resource_id")
        fallback = next((r for r in resources if r["id"] == fallback_id), None)

        matched: list[dict] = []
        for item in items:
            if len(matched) >= max_candidates:
                break
            resource, score = best_match(resources, item)
            if resource is None and fallback is not None:
                resource, score = fallback, 0.0
            if resource is None or score < min_score:
                event("debug", "match", f"跳过「{item.title[:40]}」，最高分 {score:.2f}")
                continue
            candidate_id = repo.add_candidate(run_id, item.as_row(), score, resource["id"])
            if candidate_id is None:
                continue
            event("info", "match", f"「{item.title[:40]}」→ {resource['title']}（{score:.2f}）")
            matched.append({"candidate_id": candidate_id, "item": item, "resource": resource, "score": score})
        return matched

    # ------------------------------------------------------------ 生成

    def _generate(self, run_id: int, matched: list[dict], event) -> list[dict]:
        platforms = self.settings.content_platforms
        max_drafts = max(1, int(self.settings.get("limits", "max_drafts", default=9) or 9))
        client = LLMClient(self.settings.get("llm", default={}) or {})
        event(
            "info",
            "generate",
            f"使用 {'大模型' if client.available else '模板降级'} 生成，目标平台 {len(platforms)} 个",
        )

        drafts: list[dict] = []
        for entry in matched:
            if len(drafts) >= max_drafts:
                break
            item: RawItem = entry["item"]
            resource: dict = entry["resource"]
            for platform in platforms:
                if len(drafts) >= max_drafts:
                    break
                try:
                    content = write_draft(item, resource, platform, client)
                except Exception as exc:  # writer 承诺不抛，兜底保留记录
                    event("error", "generate", f"{platform_label(platform)} 生成失败：{exc}")
                    continue
                draft = repo.add_draft(
                    {
                        "run_id": run_id,
                        "candidate_id": entry["candidate_id"],
                        "resource_id": resource["id"],
                        "platform": platform,
                        "title": content.title,
                        "body": content.body,
                        "hashtags": content.hashtags,
                        "provider": content.provider,
                        "model": content.model,
                    }
                )
                image_path = self._render_card(draft, item, resource, platform, event)
                if image_path:
                    draft["image_path"] = image_path
                drafts.append(draft)
                event("info", "generate", f"{platform_label(platform)}：「{content.title[:36]}」")
        return drafts

    def _render_card(self, draft: dict, item: RawItem, resource: dict, platform: str, event) -> str:
        draft_id = int(draft["id"])
        path = CARD_DIR / f"{draft_id}.png"
        lines: list[str] = []
        if resource.get("category"):
            lines.append(f"分类：{resource['category']}")
        if item.title:
            lines.append(f"素材：{_brief(item.title, 46)}")
        if item.summary:
            lines.append(_brief(item.summary, 58))
        if item.tags:
            lines.append("标签：" + " / ".join(item.tags[:4]))
        try:
            ok = render_card(
                path,
                title=resource["title"],
                subtitle=platform_label(platform),
                lines=lines,
                share_url=resource["share_url"],
                share_code=resource.get("share_code", ""),
                platform=platform_label(platform),
            )
        except Exception as exc:
            event("warn", "generate", f"卡片图渲染异常：{exc}")
            return ""
        if not ok:
            event("warn", "generate", "卡片图渲染失败，稿件继续保留")
            return ""
        try:
            rel = path.resolve().relative_to(ROOT).as_posix()
        except ValueError:
            rel = path.name
        repo.set_draft_image(draft_id, rel)
        return rel

    # ------------------------------------------------------------ 投放

    def _publish(
        self, run_id: int, drafts: list[dict], resources: list[dict], event
    ) -> tuple[int, int]:
        published = 0
        failed = 0
        for publisher in enabled_publishers(self.settings):
            name = publisher.name
            if name == "local_site":
                signature = _site_signature(resources, self.settings)
                if signature == repo.get_meta("site_signature") and (PUBLIC_DIR / "index.html").exists():
                    event("info", "publish", f"{publisher.label}：资源未变化，跳过重建")
                    continue
                result = self._guard(lambda: publisher.rebuild(resources, self.settings))
                repo.add_publish(
                    {
                        "draft_id": None,
                        "platform": "site",
                        "channel": name,
                        "target": result.target,
                        "url": result.url,
                        "status": result.status,
                        "error": "" if result.ok else result.message,
                        "latency_ms": result.latency_ms,
                    }
                )
                if result.status == PUBLISH_SUCCESS:
                    repo.set_meta("site_signature", signature)
                    published += 1
                elif result.status == PUBLISH_FAILED:
                    failed += 1
                event(
                    "info" if result.ok else "error",
                    "publish",
                    f"{publisher.label}：{result.message or result.status}",
                )
                continue

            for draft in drafts:
                if not publisher.supports(draft["platform"]):
                    continue
                if repo.publish_exists(int(draft["id"]), name):
                    continue
                resource = next((r for r in resources if r["id"] == draft.get("resource_id")), None)
                result = self._guard(
                    lambda: publisher.publish(draft=draft, resource=resource, settings=self.settings)
                )
                repo.add_publish(
                    {
                        "draft_id": draft["id"],
                        "platform": draft["platform"],
                        "channel": name,
                        "target": result.target,
                        "url": result.url,
                        "status": result.status,
                        "error": "" if result.ok else result.message,
                        "latency_ms": result.latency_ms,
                    }
                )
                if result.status == PUBLISH_SUCCESS:
                    published += 1
                elif result.status == PUBLISH_FAILED:
                    failed += 1
                event(
                    "info" if result.ok else "error",
                    "publish",
                    f"{publisher.label} · {platform_label(draft['platform'])}：{result.message or result.status}",
                )
        return published, failed

    @staticmethod
    def _guard(call):
        from .models import PublishResult

        try:
            return call()
        except Exception as exc:
            return PublishResult(status=PUBLISH_FAILED, message=f"{type(exc).__name__}: {exc}")


def _site_signature(resources: list[dict], settings: Settings) -> str:
    """资源站内容指纹：资源集合 + 站点标题，用来跳过没有变化的重建。"""
    cfg = settings.channel("local_site")
    payload = {
        "title": cfg.get("title"),
        "subtitle": cfg.get("subtitle"),
        "resources": [
            [
                r.get("id"),
                r.get("title"),
                r.get("keywords"),
                r.get("category"),
                r.get("share_url"),
                r.get("share_code"),
                r.get("updated_at"),
            ]
            for r in resources
        ],
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()


def _brief(text: str, limit: int) -> str:
    """截到 limit 以内；英文尽量在空格处断开，避免出现半个单词。"""
    clean = " ".join(str(text or "").split())
    if len(clean) <= limit:
        return clean
    head = clean[:limit]
    if head and head[-1].isascii() and " " in head:
        head = head.rsplit(" ", 1)[0]
    return head.rstrip(" ,.;:-") + "…"


# ---------------------------------------------------------------- 后台线程入口

def launch(settings: Settings, trigger: str = "manual") -> tuple[int, bool]:
    """在后台线程跑一轮，立即返回。"""
    runner = PipelineRunner(settings)
    existing = repo.find_running_run()
    if existing:
        return int(existing["id"]), True
    run_id = repo.create_run(trigger)

    def _work() -> None:
        with _RUN_LOCK:
            try:
                runner._execute(run_id)
            except Exception as exc:
                repo.add_event(run_id, "error", "run", f"运行异常：{exc}")
                repo.finish_run(run_id, RUN_FAILED, note=str(exc)[:400])

    threading.Thread(target=_work, name=f"pipeline-{run_id}", daemon=True).start()
    return run_id, False


def republish(draft_id: int, channels: list[str], settings: Settings) -> list[dict]:
    """单篇重投。channels 为空时使用所有启用渠道。"""
    draft = repo.get_draft(draft_id)
    if not draft:
        return [{"channel": "-", "status": PUBLISH_FAILED, "message": "稿件不存在"}]
    resource = draft.get("resource")
    targets = channels or [p.name for p in enabled_publishers(settings)]
    results: list[dict] = []
    for name in targets:
        publisher = get_publisher(name)
        if publisher is None:
            results.append({"channel": name, "status": PUBLISH_FAILED, "message": "渠道不存在"})
            continue
        if not publisher.supports(draft["platform"]):
            results.append({"channel": name, "status": PUBLISH_FAILED, "message": "该渠道不支持此平台"})
            continue
        result = PipelineRunner._guard(
            lambda: publisher.publish(draft=draft, resource=resource, settings=settings)
        )
        repo.add_publish(
            {
                "draft_id": draft_id,
                "platform": draft["platform"],
                "channel": name,
                "target": result.target,
                "url": result.url,
                "status": result.status,
                "error": "" if result.ok else result.message,
                "latency_ms": result.latency_ms,
            }
        )
        results.append({"channel": name, "status": result.status, "message": result.message})
    return results
