"""Hacker News（Algolia 公开检索接口）采集。

每轮最多 3 个查询，只保留标题、短摘要和原文链接；
没有外链的故事用讨论页链接兜底，保证 url 可用。
"""

from __future__ import annotations

from typing import Any

from ..models import RawItem
from .base import SourceError, as_list, clip, get_json

SEARCH_URL = "https://hn.algolia.com/api/v1/search"
DISCUSSION_URL = "https://news.ycombinator.com/item?id={object_id}"
MAX_QUERIES = 3
MAX_PER_QUERY = 10


class HackerNewsSource:
    name = "hackernews"

    def fetch(self, cfg: dict[str, Any]) -> list[RawItem]:
        queries = as_list(cfg.get("queries"))[:MAX_QUERIES]
        per_query = _positive_int(cfg.get("per_query"), default=4, upper=MAX_PER_QUERY)
        items: list[RawItem] = []
        for query in queries:
            payload = get_json(
                SEARCH_URL,
                {"query": query, "tags": "story", "hitsPerPage": per_query},
            )
            if not isinstance(payload, dict):
                raise SourceError("Hacker News 返回结构异常")
            for hit in payload.get("hits") or []:
                item = _to_item(hit)
                if item is not None:
                    items.append(item)
        return items


def _to_item(hit: Any) -> RawItem | None:
    if not isinstance(hit, dict):
        return None
    title = " ".join(str(hit.get("title") or hit.get("story_title") or "").split())
    if not title:
        return None
    object_id = str(hit.get("objectID") or "").strip()
    url = str(hit.get("url") or "").strip()
    if not url and object_id:
        url = DISCUSSION_URL.format(object_id=object_id)
    if not url:
        return None
    summary = clip(hit.get("story_text")) or _meta_line(hit)
    tags = ["hackernews"]
    if hit.get("author"):
        tags.append(str(hit["author"]))
    return RawItem(
        source="hackernews",
        title=title,
        url=url,
        summary=summary,
        tags=tags,
        published_at=str(hit.get("created_at") or ""),
    )


def _meta_line(hit: dict[str, Any]) -> str:
    """无正文时给一句事实型摘要，方便写作时有量感，不臆造内容。"""
    parts: list[str] = []
    points = hit.get("points")
    comments = hit.get("num_comments")
    if isinstance(points, int):
        parts.append(f"Hacker News 上获得 {points} 分")
    if isinstance(comments, int):
        parts.append(f"{comments} 条讨论")
    return "，".join(parts)


def _positive_int(value: Any, *, default: int, upper: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, min(number, upper))
