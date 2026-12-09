"""本地导出打包：把每份稿件落成「文案 + 配图」目录，供人工复制到各平台。

导出可重复执行：同一份稿件重复导出会覆盖同名目录，不会堆积重复文件。
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from ..config import ROOT, Settings
from ..models import CHANNEL_LABELS, CONTENT_PLATFORMS, PUBLISH_MANUAL, platform_label
from .base import BasePublisher, PublishResult, as_text, relative_path

_SLUG = re.compile(r"[^A-Za-z0-9_-]+")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class ExportPublisher(BasePublisher):
    name = "export"
    label = CHANNEL_LABELS["export"]
    requires: list[str] = []
    platforms = list(CONTENT_PLATFORMS)

    def _execute(
        self,
        *,
        draft: dict[str, Any],
        resource: dict[str, Any] | None,
        settings: Settings,
    ) -> PublishResult:
        base = _resolve_base(settings)
        target_dir = _draft_dir(base, draft)
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / "content.md").write_text(
            _content_markdown(draft, resource), encoding="utf-8"
        )
        (target_dir / "meta.json").write_text(
            _meta_json(draft, resource), encoding="utf-8"
        )
        _copy_card(draft, target_dir)
        return PublishResult(
            status=PUBLISH_MANUAL,
            target=relative_path(target_dir),
            message="已导出，待人工发布",
        )


def _resolve_base(settings: Settings) -> Path:
    """把配置里的导出目录解析到项目根目录内，越界直接拒绝。"""
    raw = as_text(settings.channel("export").get("dir")) or "output"
    path = Path(raw)
    if not path.is_absolute():
        path = ROOT / path
    base = path.resolve()
    if base != ROOT and ROOT not in base.parents:
        raise ValueError(f"导出目录必须位于项目根目录内：{raw}")
    return base


def _draft_dir(base: Path, draft: dict[str, Any]) -> Path:
    day = as_text(draft.get("created_at"))[:10]
    if not _DAY.match(day):
        day = datetime.now().strftime("%Y-%m-%d")
    platform = _SLUG.sub("-", as_text(draft.get("platform"))).strip("-") or "unknown"
    try:
        draft_id = int(draft.get("id"))
    except (TypeError, ValueError):
        draft_id = 0
    target = (base / day / platform / f"draft-{draft_id}").resolve()
    if base != target and base not in target.parents:
        raise ValueError("导出路径越界，已阻止写入")
    return target


def _content_markdown(draft: dict[str, Any], resource: dict[str, Any] | None) -> str:
    lines = [
        f"# {as_text(draft.get('title')) or '未命名稿件'}",
        "",
        as_text(draft.get("body")) or "（正文为空）",
        "",
        "## 投放信息",
        "",
        f"- 平台：{platform_label(as_text(draft.get('platform')))}",
        f"- 话题标签：{as_text(draft.get('hashtags')) or '（无）'}",
    ]
    if resource:
        lines += [
            f"- 资源：{as_text(resource.get('title'))}",
            f"- 分享链接：{as_text(resource.get('share_url')) or '（无）'}",
            f"- 提取码：{as_text(resource.get('share_code')) or '（无）'}",
        ]
    else:
        lines += ["- 分享链接：无关联资源", "- 提取码：（无）"]
    lines += ["", "---", "由夸克网盘 AI 推广系统导出，待人工发布。", ""]
    return "\n".join(lines)


def _meta_json(draft: dict[str, Any], resource: dict[str, Any] | None) -> str:
    payload = {
        "draft": dict(draft),
        "resource": (
            {
                "id": resource.get("id"),
                "title": as_text(resource.get("title")),
                "share_url": as_text(resource.get("share_url")),
                "share_code": as_text(resource.get("share_code")),
                "category": as_text(resource.get("category")),
            }
            if resource
            else None
        ),
        "exported_at": datetime.now().isoformat(timespec="seconds"),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def _copy_card(draft: dict[str, Any], target_dir: Path) -> bool:
    """把卡片图复制成 card.png；没有图或文件缺失时静默跳过。"""
    raw = as_text(draft.get("image_path"))
    if not raw:
        return False
    source = Path(raw)
    if not source.is_absolute():
        source = ROOT / source
    if not source.is_file():
        return False
    shutil.copyfile(source, target_dir / "card.png")
    return True
