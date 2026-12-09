"""采集源协议与公开 HTTP 基础设施。

所有采集只打公开、免登录接口，只取「标题 + 短摘要 + 原文链接」。
请求统一走 `fetch_text`：20 秒超时、失败重试一次、相邻请求间隔不少于 1 秒，
避免把轮询压力传给上游，也避免被临时限流。
"""

from __future__ import annotations

import json
import time
from typing import Any, Protocol, runtime_checkable

import httpx

from ..models import RawItem

REQUEST_TIMEOUT = 20.0
MIN_INTERVAL = 1.0

USER_AGENT = "Mozilla/5.0 (compatible; QuarkPromoBot/1.0; local personal aggregator)"

_last_request_at = 0.0


class SourceError(RuntimeError):
    """单个采集源请求失败。registry 捕获后转成 error 事件，不中断整轮。"""


@runtime_checkable
class Source(Protocol):
    """采集源只负责「按配置取回条目」，去重与截断由 registry 统一处理。"""

    name: str

    def fetch(self, cfg: dict[str, Any]) -> list[RawItem]:
        """cfg 为该源在 settings['sources'][name] 下的配置。"""
        ...


def _throttle() -> None:
    """保证两次出站请求之间至少间隔 MIN_INTERVAL 秒。"""
    global _last_request_at
    wait = MIN_INTERVAL - (time.monotonic() - _last_request_at)
    if wait > 0:
        time.sleep(wait)
    _last_request_at = time.monotonic()


def _once(url: str, params: dict[str, Any] | None) -> str:
    _throttle()
    response = httpx.get(
        url,
        params=params,
        timeout=REQUEST_TIMEOUT,
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
    )
    if response.status_code >= 400:
        raise SourceError(f"HTTP {response.status_code} {url}")
    return response.text


def fetch_text(url: str, params: dict[str, Any] | None = None) -> str:
    """GET 文本，失败重试一次；仍失败则抛 SourceError。

    只对传输异常、429 和 5xx 重试，4xx 立即失败（重试没有意义）。
    """
    try:
        return _once(url, params)
    except (httpx.HTTPError, SourceError) as exc:
        retryable = not isinstance(exc, SourceError) or _is_retryable(str(exc))
        if not retryable:
            raise
    return _once(url, params)


def _is_retryable(message: str) -> bool:
    if not message.startswith("HTTP "):
        return False
    try:
        status = int(message.split(" ", 2)[1])
    except (IndexError, ValueError):
        return False
    return status == 429 or status >= 500


def get_json(url: str, params: dict[str, Any] | None = None) -> Any:
    """GET 并解析 JSON。结构异常时抛 SourceError，交给上层记事件。"""
    raw = fetch_text(url, params)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SourceError(f"返回不是合法 JSON：{url}") from exc


def clip(text: Any, limit: int = 200) -> str:
    """压缩空白并截断，采集层只保留摘要前 limit 字。"""
    if not isinstance(text, str):
        return ""
    plain = " ".join(text.split())
    if len(plain) <= limit:
        return plain
    return plain[: max(limit - 1, 0)].rstrip() + "…"


def as_list(value: Any) -> list[str]:
    """配置项可能是字符串或列表，统一成去空白的字符串列表。"""
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    return []
