"""合规过滤：域名黑名单、协议校验、摘要截断。

采集层可能拿到各种脏数据，这一层是唯一入口过滤：
命中黑名单、非 http/https、标题为空的条目直接丢弃；摘要超长按配置截断。
"""

from __future__ import annotations

import unicodedata
from urllib.parse import urlsplit

from .models import RawItem

DEFAULT_SUMMARY_CHARS = 200
MAX_TITLE_CHARS = 200
MAX_URL_CHARS = 2000
MAX_TAGS = 8
MAX_TAG_CHARS = 40

_SCHEMES = ("http", "https")


def is_blocked(url: str, blocked_domains: list[str]) -> bool:
    """按域名（可带路径前缀）判断链接是否命中黑名单。"""
    parts = urlsplit((url or "").strip())
    host = _host(parts.netloc)
    if not host:
        return False
    path = (parts.path or "/").lower()
    for raw in blocked_domains or []:
        entry = _normalize_rule(raw)
        if not entry:
            continue
        rule_host, _, rule_path = entry.partition("/")
        if not _host_matches(host, rule_host):
            continue
        if not rule_path:
            return True
        prefix = "/" + rule_path.strip("/")
        if path == prefix or path.startswith(prefix + "/"):
            return True
    return False


def clean_item(item: RawItem, cfg: dict) -> RawItem | None:
    """返回清理后的副本；不合规返回 None。cfg 为 settings['compliance']。"""
    cfg = cfg if isinstance(cfg, dict) else {}
    blocked = cfg.get("blocked_domains")
    blocked = [str(rule) for rule in blocked] if isinstance(blocked, list) else []
    summary_chars = _positive_int(cfg.get("summary_chars"), DEFAULT_SUMMARY_CHARS)

    url = (item.url or "").strip()
    if not url or len(url) > MAX_URL_CHARS:
        return None
    parts = urlsplit(url)
    if parts.scheme.lower() not in _SCHEMES or not _host(parts.netloc):
        return None
    if is_blocked(url, blocked):
        return None

    title = _plain(item.title, MAX_TITLE_CHARS)
    if not title:
        return None

    return RawItem(
        source=(item.source or "").strip(),
        title=title,
        url=url,
        summary=_plain(item.summary, summary_chars),
        tags=_tags(item.tags),
        published_at=_plain(item.published_at, 40),
    )


def _host(netloc: str) -> str:
    host = (netloc or "").strip().lower().split("@")[-1]
    if host.startswith("["):  # IPv6 字面量
        return host.split("]")[0].lstrip("[")
    return host.split(":")[0].strip(".")


def _normalize_rule(raw: object) -> str:
    text = str(raw or "").strip().lower()
    if not text:
        return ""
    if "://" in text and text.split("://", 1)[0] not in _SCHEMES:
        return ""
    if "://" in text:
        parts = urlsplit(text)
        text = f"{parts.netloc}{parts.path}"
    text = text.lstrip("/")
    text = text.removeprefix("www.")
    return text.strip().strip("/").lower()


def _host_matches(host: str, rule_host: str) -> bool:
    if not rule_host:
        return False
    return host == rule_host or host.endswith("." + rule_host)


def _plain(text: str, limit: int) -> str:
    """去控制字符、压缩空白，超长按字符截断并补省略号。"""
    if not isinstance(text, str):
        return ""
    cleaned = "".join(
        " " if unicodedata.category(ch) in ("Cc", "Cf") else ch for ch in text
    )
    cleaned = " ".join(cleaned.split())
    if len(cleaned) <= limit:
        return cleaned
    if limit <= 0:
        return ""
    return cleaned[: limit - 1].rstrip() + "…"


def _tags(tags: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for tag in tags or []:
        value = _plain(str(tag), MAX_TAG_CHARS)
        if not value or value.lower() in seen:
            continue
        seen.add(value.lower())
        out.append(value)
        if len(out) >= MAX_TAGS:
            break
    return out


def _positive_int(value: object, default: int) -> int:
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return number if number > 0 else default
