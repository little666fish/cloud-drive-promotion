"""候选 ↔ 资源匹配打分。

打分 = 0.65 × 关键词命中率 + 0.35 × 标题字符二元组 Dice 系数。
资源没有关键词时，只按二元组算分。中文按字切，英文按空白切。

采集源里有大量英文标题（GitHub / HN），资源库关键词基本是中文，
所以命中判断要跨语言：内置一张小同义词表，并把连字符、复数归一化后再匹配。
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from ..models import RawItem

KEYWORD_WEIGHT = 0.65
DICE_WEIGHT = 0.35

# 关键词按逗号/分号/顿号/竖线分隔；空格是词的一部分，"open source" 不能被拆开。
_KEYWORD_SPLIT = re.compile(r"[,，、;；|]+")
_SEPARATORS = re.compile(r"[-_/·•]+")

# 同一行的词视为同义，命中任意一个即算命中。只收高频、无歧义的词。
_ALIAS_GROUPS: tuple[tuple[str, ...], ...] = (
    ("ai", "人工智能", "artificial intelligence", "大模型", "llm", "agi"),
    ("工具", "tool", "tools", "utility", "utilities", "app", "apps"),
    ("开源", "open source", "opensource", "oss"),
    ("效率", "efficiency", "efficient", "productivity", "productive"),
    ("自动化", "automation", "automated", "automate", "workflow"),
    ("模型", "model", "models", "checkpoint"),
    ("软件", "software", "application"),
    ("编程", "code", "coding", "programming", "developer", "开发"),
    ("教程", "tutorial", "tutorials", "guide", "文档", "docs"),
    ("资料", "resource", "resources", "素材", "合集", "collection"),
    ("免费", "free", "opensource", "开源"),
    ("设计", "design", "figma", "ui", "ux"),
    ("模板", "template", "templates", "preset", "presets"),
    ("剪辑", "video editing", "editor", "edit", "剪辑软件"),
    ("搜索", "search", "retrieval", "rag"),
    ("数据", "data", "dataset", "datasets"),
    ("分析", "analysis", "analytics", "insight"),
    ("学习", "learn", "learning", "study", "course", "教程"),
    ("写作", "writing", "writer", "copywriting", "文案"),
    ("笔记", "note", "notes", "notebook", "知识库"),
    ("安全", "security", "secure", "privacy", "隐私"),
    ("职场", "career", "work", "office", "办公"),
    ("浏览器", "browser", "chrome", "extension", "插件"),
    ("手机", "mobile", "android", "ios", "app"),
    ("图片", "image", "images", "photo", "图库"),
    ("音频", "audio", "music", "podcast", "播客"),
)

_VARIANTS: dict[str, frozenset[str]] = {}
_GROUP_INDEX: dict[str, int] = {}


def _normalize(text: str) -> str:
    """NFKC + 小写 + 把连字符/下划线/斜杠折成空格，消除 open-source 这类写法差异。"""
    folded = unicodedata.normalize("NFKC", text or "").lower()
    return _SEPARATORS.sub(" ", folded)


def _build_variants() -> None:
    for index, group in enumerate(_ALIAS_GROUPS):
        normalized = {_normalize(word).strip() for word in group}
        normalized.discard("")
        frozen = frozenset(normalized)
        for word in frozen:
            _VARIANTS.setdefault(word, frozen)
            _GROUP_INDEX.setdefault(word, index)


_build_variants()


def _group_key(keyword: str) -> str:
    """同义词归到同一组，避免「AI / 模型 / llm」被重复计数而稀释命中率。"""
    normalized = _normalize(keyword).strip()
    index = _GROUP_INDEX.get(normalized)
    return f"g{index}" if index is not None else f"k{normalized}"


def _variants(keyword: str) -> frozenset[str]:
    normalized = _normalize(keyword).strip()
    found = _VARIANTS.get(normalized)
    if found:
        return found
    return frozenset({normalized}) if normalized else frozenset()


def best_match(resources: list[dict], item: RawItem) -> tuple[dict | None, float]:
    """返回得分最高的资源与 0..1 的分数；无资源或全 0 返回 (None, 0.0)。"""
    if not resources:
        return None, 0.0

    haystack = _haystack(item)
    item_bigrams = _bigrams(_tokens(item.title))

    best_resource: dict | None = None
    best_score = 0.0
    for resource in resources:
        if not isinstance(resource, dict):
            continue
        score = _score(resource, haystack, item_bigrams)
        if score > best_score:
            best_score = score
            best_resource = resource

    if best_resource is None or best_score <= 0.0:
        return None, 0.0
    return best_resource, round(min(best_score, 1.0), 4)


def _score(resource: dict, haystack: str, item_bigrams: set[str]) -> float:
    keywords = _resource_keywords(resource)
    title = str(resource.get("title") or "")
    category = str(resource.get("category") or "")
    dice = _dice(item_bigrams, _bigrams(_tokens(f"{title} {category}")))
    if not keywords:
        return dice
    groups: dict[str, str] = {}
    for keyword in keywords:
        groups.setdefault(_group_key(keyword), keyword)
    hits = sum(1 for keyword in groups.values() if any(_hit(haystack, variant) for variant in _variants(keyword)))
    return KEYWORD_WEIGHT * (hits / len(groups)) + DICE_WEIGHT * dice


def _resource_keywords(resource: dict[str, Any]) -> list[str]:
    raw = resource.get("keywords")
    if isinstance(raw, (list, tuple)):
        parts = [str(part) for part in raw]
    else:
        parts = _KEYWORD_SPLIT.split(str(raw or ""))
    return [part.strip().lower() for part in parts if part.strip()]


def _haystack(item: RawItem) -> str:
    pieces = [item.title, item.summary, " ".join(item.tags)]
    return _normalize(" ".join(piece for piece in pieces if piece))


def _hit(haystack: str, keyword: str) -> bool:
    """英文按词边界并容忍复数，中文直接子串匹配。haystack 已归一化。"""
    keyword = _normalize(keyword).strip()
    if not keyword:
        return False
    if keyword.isascii():
        pattern = rf"(?<![a-z0-9]){re.escape(keyword)}(?:s|es)?(?![a-z0-9])"
        return re.search(pattern, haystack) is not None
    return keyword in haystack


def _tokens(text: str) -> list[str]:
    """中文逐字成词，英文与数字按连续串成词，标点作为分隔。"""
    normalized = _normalize(text)
    tokens: list[str] = []
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            tokens.append("".join(buffer))
            buffer.clear()

    for char in normalized:
        if _is_cjk(char):
            flush()
            tokens.append(char)
        elif char.isalnum():
            buffer.append(char)
        else:
            flush()
    flush()
    return tokens


def _is_cjk(char: str) -> bool:
    code = ord(char)
    return (
        0x4E00 <= code <= 0x9FFF
        or 0x3400 <= code <= 0x4DBF
        or 0xF900 <= code <= 0xFAFF
    )


def _bigrams(tokens: list[str]) -> set[str]:
    if not tokens:
        return set()
    if len(tokens) == 1:
        return {tokens[0]}
    return {tokens[i] + tokens[i + 1] for i in range(len(tokens) - 1)}


def _dice(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return 2 * len(left & right) / (len(left) + len(right))
