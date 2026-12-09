"""领域类型与常量。

状态枚举、平台标签、以及跨模块传递的数据结构都放在这里，
其他模块只依赖本文件，避免相互 import 形成环。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------- 枚举

DRAFT_GENERATED = "generated"
DRAFT_FAILED = "failed"
DRAFT_STATUSES = (DRAFT_GENERATED, DRAFT_FAILED)

PUBLISH_SUCCESS = "success"
PUBLISH_FAILED = "failed"
PUBLISH_MANUAL = "manual"
PUBLISH_STATUSES = (PUBLISH_SUCCESS, PUBLISH_FAILED, PUBLISH_MANUAL)

RUN_RUNNING = "running"
RUN_SUCCESS = "success"
RUN_PARTIAL = "partial"
RUN_FAILED = "failed"
RUN_STATUSES = (RUN_RUNNING, RUN_SUCCESS, RUN_PARTIAL, RUN_FAILED)

RANGE_DAY = "day"
RANGE_MONTH = "month"
RANGE_YEAR = "year"
RANGES = (RANGE_DAY, RANGE_MONTH, RANGE_YEAR)

# 内容平台：AI 要按这些平台的风格分别写稿
CONTENT_PLATFORMS: dict[str, str] = {
    "wechat_mp": "微信公众号",
    "zhihu": "知乎",
    "tieba": "百度贴吧",
    "xiaohongshu": "小红书",
    "csdn": "CSDN",
    "bilibili": "B站专栏",
}

# 渠道：把稿件送出去的方式
CHANNEL_LABELS: dict[str, str] = {
    "local_site": "自建资源搜索站",
    "export": "本地导出打包",
    "webhook": "Webhook 推送",
    "wechat_mp": "公众号官方接口",
}

PLATFORM_LABELS: dict[str, str] = {**CONTENT_PLATFORMS, "site": "资源站", "webhook": "Webhook"}


def platform_label(key: str) -> str:
    """未知平台原样返回，避免面板出现空白单元格。"""
    return PLATFORM_LABELS.get(key, key)


# ---------------------------------------------------------------- 采集


@dataclass(slots=True)
class RawItem:
    """采集源产出的原始条目。只保留标题、短摘要、原文链接，规避版权风险。"""

    source: str
    title: str
    url: str
    summary: str = ""
    tags: list[str] = field(default_factory=list)
    published_at: str = ""

    def as_row(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "title": self.title.strip(),
            "url": self.url.strip(),
            "summary": self.summary.strip(),
            "tags": ",".join(t.strip() for t in self.tags if t.strip()),
        }


# ---------------------------------------------------------------- 投放


@dataclass(slots=True)
class PublishResult:
    status: Literal["success", "failed", "manual"]
    target: str = ""
    url: str = ""
    message: str = ""
    latency_ms: int = 0

    @property
    def ok(self) -> bool:
        return self.status in (PUBLISH_SUCCESS, PUBLISH_MANUAL)


# ---------------------------------------------------------------- API 入参


class ResourceIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    keywords: str = ""
    share_url: str = Field(min_length=1, max_length=2000)
    share_code: str = Field(default="", max_length=32)
    category: str = Field(default="", max_length=64)
    note: str = Field(default="", max_length=500)
    active: int = 1


class SettingsIn(BaseModel):
    """整份设置覆盖写入。前端每次提交完整对象，避免局部合并的歧义。"""

    payload: dict[str, Any]


class ImportIn(BaseModel):
    text: str = Field(min_length=1)
    format: Literal["auto", "csv", "json"] = "auto"


class RepublishIn(BaseModel):
    channels: list[str] = Field(default_factory=list)
