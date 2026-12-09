"""采集源注册表与统一去重。

registry 是 runner 唯一需要认识的采集入口：它按配置逐个调用已启用的源，
把单源异常降级成 error 事件，最后做同源同链接去重并限制总条数。
"""

from __future__ import annotations

from itertools import zip_longest
from typing import Any, Callable

from ..models import RawItem
from .base import Source
from .github import GithubSource
from .hackernews import HackerNewsSource
from .rss import RssSource

MAX_ITEMS = 30

OnEvent = Callable[[str, str, str], None]

_BUILDERS: dict[str, Callable[[], Source]] = {
    "github": GithubSource,
    "hackernews": HackerNewsSource,
    "rss": RssSource,
}


def collect(settings: Any, on_event: OnEvent) -> list[RawItem]:
    """按 settings['sources'] 采集。单源异常只回调 error 事件，不抛出。"""
    per_source: list[list[RawItem]] = []
    for name, builder in _BUILDERS.items():
        cfg = _section(settings, name)
        if not bool(cfg.get("enabled")):
            continue
        source = builder()
        on_event("info", "collect", f"开始采集 {name}")
        try:
            items = source.fetch(cfg)
        except Exception as exc:  # 单源失败不影响其他源
            on_event("error", "collect", f"采集源 {name} 失败：{exc}")
            continue
        for message in getattr(source, "errors", []) or []:
            on_event("error", "collect", str(message))
        on_event("info", "collect", f"{name} 采集到 {len(items)} 条")
        per_source.append(items)

    deduped = _dedupe(_interleave(per_source))
    on_event("info", "collect", f"采集完成：去重后 {len(deduped)} 条")
    return deduped


def _interleave(groups: list[list[RawItem]]) -> list[RawItem]:
    """轮流取各源的条目，避免单个源把 30 条配额占满。"""
    merged: list[RawItem] = []
    for row in zip_longest(*groups):
        merged.extend(item for item in row if item is not None)
    return merged


def _dedupe(items: list[RawItem]) -> list[RawItem]:
    seen: set[tuple[str, str]] = set()
    unique: list[RawItem] = []
    for item in items:
        title = (item.title or "").strip()
        url = (item.url or "").strip()
        if not title or not url:
            continue
        key = (item.source, url.rstrip("/").lower())
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
        if len(unique) >= MAX_ITEMS:
            break
    return unique


def _section(settings: Any, name: str) -> dict[str, Any]:
    """兼容 Settings 对象与普通 dict 两种传参。"""
    try:
        value = settings.get("sources", name, default={})
    except TypeError:
        sources = settings.get("sources", {}) if hasattr(settings, "get") else {}
        value = sources.get(name, {}) if isinstance(sources, dict) else {}
    return value if isinstance(value, dict) else {}
