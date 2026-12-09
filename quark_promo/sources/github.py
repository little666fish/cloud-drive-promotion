"""GitHub 公开搜索采集。

接口免登录，未认证限流约 10 次/分钟，因此每轮最多 3 个查询。
只取仓库全名、描述前 200 字和仓库链接，不拉取任何代码或 README。
"""

from __future__ import annotations

from typing import Any

from ..models import RawItem
from .base import SourceError, as_list, clip, get_json

SEARCH_URL = "https://api.github.com/search/repositories"
MAX_QUERIES = 3
MAX_PER_QUERY = 10


class GithubSource:
    name = "github"

    def fetch(self, cfg: dict[str, Any]) -> list[RawItem]:
        queries = as_list(cfg.get("queries"))[:MAX_QUERIES]
        per_query = _positive_int(cfg.get("per_query"), default=4, upper=MAX_PER_QUERY)
        items: list[RawItem] = []
        for query in queries:
            payload = get_json(
                SEARCH_URL,
                {
                    "q": query,
                    "sort": "stars",
                    "order": "desc",
                    "per_page": per_query,
                },
            )
            if not isinstance(payload, dict):
                raise SourceError("GitHub 搜索返回结构异常")
            for repo in payload.get("items") or []:
                item = _to_item(repo)
                if item is not None:
                    items.append(item)
        return items


def _to_item(repo: Any) -> RawItem | None:
    if not isinstance(repo, dict):
        return None
    url = str(repo.get("html_url") or "").strip()
    full_name = str(repo.get("full_name") or repo.get("name") or "").strip()
    if not url or not full_name:
        return None
    tags = [str(repo.get("language") or "").strip(), "github"]
    tags.extend(str(topic).strip() for topic in (repo.get("topics") or [])[:5])
    return RawItem(
        source="github",
        title=full_name,
        url=url,
        summary=clip(repo.get("description")),
        tags=[tag for tag in tags if tag][:8],
        published_at=str(repo.get("pushed_at") or repo.get("updated_at") or ""),
    )


def _positive_int(value: Any, *, default: int, upper: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, min(number, upper))
