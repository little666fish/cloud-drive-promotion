"""按平台生成文案：四套提示词 + 输出清洗 + 模板降级。

`write_draft` 永不抛异常：没有 Key、请求失败、返回空或解析不出正文，
都会落到模板写作，provider 记为 template，保证流水线照常落库。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from ..models import RawItem
from .llm import LLMClient

logger = logging.getLogger(__name__)

DEFAULT_PLATFORM = "tieba"

SYSTEM_PROMPT = """你是一名中文自媒体作者，替一位网盘资源运营者写可以直接发布的中文文案。
硬性要求：
1. 不要使用「首先」「其次」「总之」「综上」「总而言之」这些词。
2. 不要使用长破折号，也不要用英文 em dash。
3. 至少写出 3 个具体信息：具体数字（年份、数量、版本号）、具体文件名或工具名、具体使用场景。
4. 只写素材和资源里出现过的事实，不编造价格、效果、下载量、用户评价。
5. 分享链接和提取码要自然写进正文，不要只丢在最后一行。
6. 不要输出 Markdown 代码块，不要解释你在做什么，不要写「以下是文案」。
7. 语气像真人分享，句子长短交错，不要每段都用同一种句式。"""

PLATFORM_PROMPTS: dict[str, dict[str, str]] = {
    "wechat_mp": {
        "name": "微信公众号",
        "length": "800-1200 字",
        "structure": (
            "盘点体。开头一段写读者痛点，中间 3-4 个小标题，"
            "每个小标题单独一行、用「1. 」「2. 」这样的数字开头，"
            "每个小标题下写 1-2 段，结尾一段给行动指引。"
        ),
        "title_limit": "40",
    },
    "zhihu": {
        "name": "知乎",
        "length": "600-900 字",
        "structure": (
            "第一人称干货回答。开头直接给结论或清单，中间 2-4 个要点用"
            "「1. 」「2. 」编号，结尾补一句使用提醒。像从业者在分享经验。"
        ),
        "title_limit": "50",
    },
    "tieba": {
        "name": "百度贴吧",
        "length": "150-250 字",
        "structure": (
            "互助口气的短帖。写 3-5 个短段，每段 1-2 句，"
            "说清楚这是什么、适合谁、怎么拿，不要营销腔。"
        ),
        "title_limit": "40",
    },
    "xiaohongshu": {
        "name": "小红书",
        "length": "300 字左右",
        "structure": (
            "短句分段，每段开头可以用 1 个 emoji。开头一句钩子，"
            "中间 3-4 行要点，结尾一句号召，最后单独一行输出 6 个话题标签。"
        ),
        "title_limit": "20",
    },
}

_TITLE_RE = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:\*\*)?\s*(?:标题|题目)\s*(?:\*\*)?\s*[:：]\s*"
    r"(?:\*\*)?\s*(.+?)\s*$"
)
_TAG_RE = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:\*\*)?\s*(?:话题|标签|hashtags?)\s*(?:\*\*)?\s*[:：]\s*"
    r"(?:\*\*)?\s*(.+?)\s*$",
    re.IGNORECASE,
)
_FENCE_RE = re.compile(r"^\s*```.*$", re.MULTILINE)
_HASHTAG_RE = re.compile(r"#([\w\u4e00-\u9fff]{1,20})")
_BLANK_RE = re.compile(r"\n{3,}")

_FIXED_TAGS = ("夸克网盘", "资源分享", "效率工具", "网盘资源", "免费资源", "干货分享")


@dataclass(slots=True)
class DraftContent:
    title: str
    body: str
    hashtags: str
    provider: str
    model: str


def write_draft(
    item: RawItem,
    resource: dict,
    platform: str,
    client: LLMClient,
) -> DraftContent:
    """按平台写稿；任何异常都降级为模板，保证永不抛错。"""
    key = platform if platform in PLATFORM_PROMPTS else DEFAULT_PLATFORM
    resource = resource if isinstance(resource, dict) else {}
    if not isinstance(item, RawItem):
        item = RawItem(source="", title="", url="")
    if client is not None and getattr(client, "available", False):
        try:
            result = client.complete(SYSTEM_PROMPT, _user_prompt(key, item, resource))
            draft = _parse_llm(result.text, key, item, resource, result.provider, result.model)
            if draft is not None:
                return draft
            logger.warning("大模型输出无法解析成文案，降级模板：platform=%s", key)
        except Exception as exc:  # 降级是契约的一部分，不能让整轮失败
            logger.warning("大模型写作失败，降级模板：platform=%s err=%s", key, exc)
    try:
        return _template_draft(item, resource, key)
    except Exception as exc:  # 最后一道兜底，保证 write_draft 永不抛
        logger.warning("模板写作失败，改用最小文案：platform=%s err=%s", key, exc)
        return _minimal_draft(resource)


def _minimal_draft(resource: dict) -> DraftContent:
    url = str(resource.get("share_url") or "").strip()
    code = str(resource.get("share_code") or "").strip()
    name = " ".join(str(resource.get("title") or "精选资源包").split())
    body = f"这次分享的是{name}。"
    if url:
        body += f"\n\n分享链接：{url}"
        if code:
            body += f"\n提取码：{code}"
        body += "\n需要的自取。"
    return DraftContent(
        title=_clip(name, 30) or "资源分享",
        body=body,
        hashtags="",
        provider="template",
        model="template",
    )


# ================================================================ 提示词


def _user_prompt(platform: str, item: RawItem, resource: dict) -> str:
    spec = PLATFORM_PROMPTS[platform]
    facts = _facts(item, resource)
    tail = (
        "最后一行输出「话题：#标签1 #标签2 …」，一共 6 个标签。"
        if platform == "xiaohongshu"
        else "不要输出话题标签行。"
    )
    return "\n".join(
        [
            f"平台：{spec['name']}，正文 {spec['length']}。",
            f"结构：{spec['structure']}",
            f"标题不超过 {spec['title_limit']} 个字。",
            "",
            "素材（公开信息，只能引用，不要展开转载）：",
            f"- 标题：{facts['item_title']}",
            f"- 来源：{facts['source']}",
            f"- 摘要：{facts['summary'] or '无，只有标题和链接'}",
            f"- 原文链接：{facts['item_url']}",
            "",
            "要推广的网盘资源：",
            f"- 名称：{facts['resource']}",
            f"- 分类：{facts['category'] or '综合'}",
            f"- 关键词：{facts['keywords'] or '无'}",
            f"- 分享链接：{facts['url'] or '暂无'}",
            f"- 提取码：{facts['code'] or '无'}",
            f"- 运营备注：{facts['note'] or '无'}",
            "",
            f"输出格式：第一行写「标题：xxx」，空一行后写正文。{tail}",
            "分享链接和提取码必须原样出现，不要改写、不要插空格。",
        ]
    )


# ================================================================ 大模型输出清洗


def _parse_llm(
    text: str,
    platform: str,
    item: RawItem,
    resource: dict,
    provider: str,
    model: str,
) -> DraftContent | None:
    cleaned = _FENCE_RE.sub("", text or "").strip()
    title = ""
    hashtags = ""
    body_lines: list[str] = []
    for line in cleaned.splitlines():
        stripped = line.strip()
        matched_title = _TITLE_RE.match(stripped)
        matched_tag = _TAG_RE.match(stripped)
        if matched_title and not title:
            title = _clean_title(matched_title.group(1))
            continue
        if matched_tag:
            hashtags = _normalize_tags(hashtags, matched_tag.group(1))
            continue
        body_lines.append(line)

    body = _BLANK_RE.sub("\n\n", "\n".join(body_lines)).strip()
    if not body:
        return None

    if platform == "xiaohongshu":
        inline = _HASHTAG_RE.findall(body)
        if len(inline) >= 3:
            hashtags = _normalize_tags(hashtags, " ".join(inline))
            body = _HASHTAG_RE.sub("", body)
            body = re.sub(r"[ \t]{2,}", " ", body).strip()
            body = _BLANK_RE.sub("\n\n", body)
        hashtags = _complete_tags(hashtags, resource)
    else:
        hashtags = ""

    if not title:
        title = _fallback_title(item, resource, platform)
    title = _clip(title, int(PLATFORM_PROMPTS[platform]["title_limit"]))
    body = _ensure_share(body, resource)
    if not body:
        return None
    return DraftContent(
        title=title,
        body=body,
        hashtags=hashtags,
        provider=provider,
        model=model,
    )


def _clean_title(text: str) -> str:
    title = " ".join(text.replace("**", " ").split())
    return title.strip("「」【】\"'“”")


def _normalize_tags(current: str, extra: str) -> str:
    names: list[str] = []
    for chunk in re.split(r"[\s,，、]+", f"{current} {extra}".strip()):
        name = chunk.replace("**", "").strip().lstrip("#").strip()
        if name and name not in names:
            names.append(name)
    return " ".join(f"#{name}" for name in names)


def _complete_tags(current: str, resource: dict) -> str:
    names = [name for name in current.split() if name.startswith("#")]
    for name in _generated_tags(resource):
        tag = f"#{name}"
        if tag not in names:
            names.append(tag)
        if len(names) >= 6:
            break
    return " ".join(names[:6])


def _generated_tags(resource: dict) -> list[str]:
    names: list[str] = []
    for raw in (resource.get("category"), *_keywords(resource)[:2], *_FIXED_TAGS):
        name = re.sub(r"[^\w\u4e00-\u9fff]", "", str(raw or ""))[:12]
        if name and name not in names:
            names.append(name)
    return names


def _ensure_share(body: str, resource: dict) -> str:
    url = str(resource.get("share_url") or "").strip()
    code = str(resource.get("share_code") or "").strip()
    text = body.rstrip()
    if not url:
        return text
    if url in text:
        if code and code not in text:
            text += f"\n\n提取码：{code}"
        return text
    text += f"\n\n分享链接：{url}"
    if code:
        text += f"\n提取码：{code}"
    return text


# ================================================================ 模板降级


def _template_draft(item: RawItem, resource: dict, platform: str) -> DraftContent:
    facts = _facts(item, resource)
    builders = {
        "wechat_mp": _wechat_template,
        "zhihu": _zhihu_template,
        "tieba": _tieba_template,
        "xiaohongshu": _xiaohongshu_template,
    }
    body, hashtags = builders[platform](facts)
    title = _fallback_title(item, resource, platform)
    return DraftContent(
        title=title,
        body=_ensure_share(_BLANK_RE.sub("\n\n", body.strip()), resource),
        hashtags=hashtags,
        provider="template",
        model="template",
    )


def _tieba_template(f: dict[str, str]) -> tuple[str, str]:
    body = "\n\n".join(
        [
            f"最近在{f['source']}看到「{f['item_title']}」，顺手把相关的网盘资源整理好了："
            f"{f['resource']}。",
            f"{_resource_line(f)}适合{f['audience']}，转存之后直接看，"
            "不用再一篇篇翻原帖。",
            _share_block(f),
            "需要的自取，链接挂了在楼里说一声，我看到就补。",
        ]
    )
    return body, ""


def _zhihu_template(f: dict[str, str]) -> tuple[str, str]:
    source_line = (
        f"源头上，这份资源对应的是{f['source']}上的「{f['item_title']}」。"
        if f["item_title"]
        else ""
    )
    body = "\n\n".join(
        [
            f"先说结论：{f['resource']}是我最近整理的一份"
            f"{f['category'] or '实用'}资源，省掉了自己到处翻的时间。{source_line}",
            f"{_resource_line(f)}如果你正好在找这方面的东西，可以直接存下来，"
            "文件都在网盘里，不用注册别的账号。",
            f"适合{f['audience']}。不太适合只想收藏、不打算打开的人，"
            "这类资源存了不看等于没存。",
            _share_block(f),
            "提醒一句：先转存到自己的网盘再打开，链接被平台限流时也不影响使用。",
        ]
    )
    return body, ""


def _wechat_template(f: dict[str, str]) -> tuple[str, str]:
    body = "\n\n".join(
        [
            f"这周在{f['source']}上翻到「{f['item_title']}」，看完顺手整理成了一份"
            f"{f['resource']}。如果你也在找{f['category'] or '这类'}资料，可以往下看。",
            f"1. 这份资源解决什么问题\n\n"
            f"{_resource_line(f)}它把散在各处的资料收在一个地方，"
            "省掉反复搜索和比对版本的时间。",
            f"2. 适合谁\n\n"
            f"适合{f['audience']}。拿到之后建议先看目录，"
            "挑当前用得上的两三份，剩下的留作备查。",
            f"3. 怎么拿\n\n{_share_block(f)}",
            "4. 一点提醒\n\n"
            "链接有时效，建议先转存再打开。文件如果和你预期的不一样，"
            "直接在评论区说，我按反馈补充。",
        ]
    )
    return body, ""


def _xiaohongshu_template(f: dict[str, str]) -> tuple[str, str]:
    body = "\n\n".join(
        [
            f"最近挖到一份{f['category'] or '实用'}资源，整理得挺全 📦",
            f"{f['resource']}\n\n"
            f"1. 源头是{f['source']}上的「{f['item_title']}」\n"
            f"2. 适合{f['audience']}\n"
            "3. 文件都在网盘里，转存后直接看\n"
            "4. 链接和提取码放在下面，自取 ✨",
            _share_block(f),
            "先转存再打开，链接失效喊我补 🔥",
        ]
    )
    tags = f["tags"]
    return body, tags


def _facts(item: RawItem, resource: dict) -> dict[str, str]:
    resource = resource if isinstance(resource, dict) else {}
    return {
        "resource": _clip(" ".join(str(resource.get("title") or "精选资源包").split()), 60),
        "category": " ".join(str(resource.get("category") or "").split()),
        "keywords": " ".join(str(resource.get("keywords") or "").split()),
        "url": str(resource.get("share_url") or "").strip(),
        "code": str(resource.get("share_code") or "").strip(),
        "note": " ".join(str(resource.get("note") or "").split()),
        "source": _source_label(item.source),
        "item_title": _clip(" ".join((item.title or "").split()), 60) or "一条公开热点",
        "item_url": (item.url or "").strip(),
        "summary": " ".join((item.summary or "").split()),
        "audience": _audience(resource),
        "tags": " ".join(f"#{name}" for name in _generated_tags(resource)[:6]),
    }


def _resource_line(f: dict[str, str]) -> str:
    if f["category"]:
        return f"资源方向是{f['category']}，"
    if f["keywords"]:
        return f"资源主要覆盖 {f['keywords']}，"
    return "资源是整理好的现成文件，"


def _share_block(f: dict[str, str]) -> str:
    if not f["url"]:
        return "资源链接还没配好，配好之后我会补在评论区。"
    block = f"分享链接：{f['url']}"
    if f["code"]:
        block += f"\n提取码：{f['code']}"
    return block


def _audience(resource: dict) -> str:
    category = str(resource.get("category") or "").strip()
    keywords = _keywords(resource)
    if category:
        return f"关注{category}、想少走弯路的人"
    if keywords:
        return f"平时会用到{keywords[0]}的人"
    return "喜欢自己动手找工具、攒资料的人"


def _keywords(resource: dict) -> list[str]:
    raw = resource.get("keywords")
    if isinstance(raw, (list, tuple)):
        parts: list[str] = [str(part) for part in raw]
    else:
        parts = re.split(r"[,，、;；|\s]+", str(raw or ""))
    return [part.strip() for part in parts if part.strip()]


def _source_label(source: str) -> str:
    return {
        "github": "GitHub 热门仓库",
        "hackernews": "Hacker News",
        "rss": "订阅的博客",
    }.get((source or "").strip().lower(), "公开来源")


def _fallback_title(item: RawItem, resource: dict, platform: str) -> str:
    facts = _facts(item, resource)
    limit = int(PLATFORM_PROMPTS[platform]["title_limit"])
    if platform == "wechat_mp":
        decorated = f"{facts['resource']}：这次一次整理齐"
    elif platform == "zhihu":
        decorated = f"{facts['item_title']}值得收藏吗？我整理了{facts['resource']}"
    elif platform == "xiaohongshu":
        decorated = f"{facts['resource']}｜直接存 📦"
    else:
        decorated = f"{facts['resource']}，需要的自取"
    title = " ".join(decorated.split())
    if len(title) <= limit:
        return title
    # 装饰语放不下时优先保留完整资源名，避免把括号里的数字截断。
    base = " ".join(facts["resource"].split())
    if len(base) <= limit:
        return base
    return _clip(base, limit)


def _clip(text: str, limit: int) -> str:
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    if limit <= 1:
        return text[:limit]
    return text[: limit - 1].rstrip() + "…"
