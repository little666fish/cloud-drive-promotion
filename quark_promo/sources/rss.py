"""白名单 RSS / Atom 采集。

用标准库 xml.etree 解析，同时支持 RSS 2.0 与 Atom 1.0。
标题和摘要统一剥掉 HTML 标签并做实体反转义；没有链接的条目直接跳过。
单个 Feed 失败只记一条错误，不影响同源其他 Feed。
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from typing import Any

from ..models import RawItem
from .base import SourceError, as_list, clip, fetch_text

MAX_FEEDS = 5
MAX_PER_FEED = 10
SUMMARY_CHARS = 200

_TAG_RE = re.compile(r"<[^>]{0,800}>")
_SCRIPT_RE = re.compile(r"<(script|style)\b.*?</\1>", re.IGNORECASE | re.DOTALL)


class RssSource:
    name = "rss"

    def __init__(self) -> None:
        self.errors: list[str] = []

    def fetch(self, cfg: dict[str, Any]) -> list[RawItem]:
        self.errors = []
        feeds = [url for url in as_list(cfg.get("feeds")) if _is_http(url)][:MAX_FEEDS]
        per_feed = _positive_int(cfg.get("per_feed"), default=3, upper=MAX_PER_FEED)
        items: list[RawItem] = []
        for feed_url in feeds:
            try:
                items.extend(self._fetch_feed(feed_url, per_feed))
            except (SourceError, ET.ParseError) as exc:
                self.errors.append(f"RSS 源失败：{feed_url}（{exc}）")
        if not feeds:
            self.errors.append("RSS 未配置可用的 Feed 地址")
        return items

    def _fetch_feed(self, feed_url: str, per_feed: int) -> list[RawItem]:
        raw = fetch_text(feed_url)
        root = ET.fromstring(raw)
        entries = [node for node in root.iter() if _local(node.tag) in ("item", "entry")]
        items: list[RawItem] = []
        for entry in entries[:per_feed]:
            item = _to_item(entry)
            if item is not None:
                items.append(item)
        return items


def _to_item(entry: ET.Element) -> RawItem | None:
    title = _plain(_first_text(entry, ("title",)))
    url = _first_link(entry)
    if not title or not url:
        return None
    summary = _plain(
        _first_text(entry, ("description", "summary", "content", "encoded"))
    )
    tags = _categories(entry)
    return RawItem(
        source="rss",
        title=title,
        url=url,
        summary=clip(summary, SUMMARY_CHARS),
        tags=tags,
        published_at=_first_text(entry, ("pubdate", "published", "updated", "date")),
    )


def _local(tag: Any) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1].lower()


def _first_text(node: ET.Element, names: tuple[str, ...]) -> str:
    for child in node:
        if _local(child.tag) in names:
            text = "".join(child.itertext()).strip()
            if text:
                return text
    return ""


def _first_link(node: ET.Element) -> str:
    for child in node:
        if _local(child.tag) != "link":
            continue
        href = (child.get("href") or "").strip()
        if href:
            rel = (child.get("rel") or "alternate").strip().lower()
            if rel in ("self", "enclosure", "replies"):
                continue
            if _is_http(href):
                return href
        else:
            text = "".join(child.itertext()).strip()
            if _is_http(text):
                return text
    return ""


def _categories(node: ET.Element) -> list[str]:
    found: list[str] = []
    for child in node:
        if _local(child.tag) != "category":
            continue
        value = (child.get("term") or "").strip() or "".join(child.itertext()).strip()
        if value:
            found.append(value)
    return found[:5]


def _plain(text: str) -> str:
    """剥 HTML 标签并反转义实体，压缩空白。"""
    if not text:
        return ""
    cleaned = _SCRIPT_RE.sub(" ", text)
    cleaned = _TAG_RE.sub(" ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = _TAG_RE.sub(" ", cleaned)
    return " ".join(cleaned.split())


def _is_http(url: str) -> bool:
    lowered = url.strip().lower()
    return lowered.startswith("http://") or lowered.startswith("https://")


def _positive_int(value: Any, *, default: int, upper: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, min(number, upper))
