"""投放渠道的公共契约与统一护栏。

runner 只认 PublishResult：不管渠道底层是写文件、发 HTTP 还是被微信拒绝，
都必须把结果折叠成一个状态，绝不把异常抛回流水线。
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable, Protocol, runtime_checkable
from urllib.parse import urlsplit

from ..config import ROOT, Settings
from ..models import PUBLISH_FAILED, PublishResult

__all__ = [
    "BasePublisher",
    "Publisher",
    "PublishResult",
    "as_text",
    "elapsed_ms",
    "relative_path",
    "safe_url",
    "timed",
]


@runtime_checkable
class Publisher(Protocol):
    """渠道契约。registry 按这些字段建表，api 按这些字段渲染渠道面板。"""

    name: str
    label: str
    # 前置条件说明，直接展示在面板上，例如 ["appid / secret", "公众号 IP 白名单"]。
    requires: list[str]
    # 该渠道能在 publishes.platform 上留下的平台标记，面板据此展示「可承接」。
    # 与 supports() 分开：local_site 产出 site 标记，但不接单篇稿件。
    platforms: list[str]

    def supports(self, platform: str) -> bool:
        """能否承接这个平台的单篇稿件。"""
        ...

    def publish(
        self,
        *,
        draft: dict[str, Any],
        resource: dict[str, Any] | None,
        settings: Settings,
    ) -> PublishResult:
        """投放一份稿件，永不抛异常。"""
        ...


def elapsed_ms(started: float) -> int:
    """perf_counter 起点到现在的毫秒数，至少 0。"""
    return max(0, int(round((time.perf_counter() - started) * 1000)))


def timed(
    action: Callable[..., PublishResult],
    *,
    label: str,
    **kwargs: Any,
) -> PublishResult:
    """执行一次投递，兜住所有异常并记下耗时。

    渠道内部可以放心让它炸：这里统一转成 failed，并把异常类型写进 message，
    面板据此能看出是网络问题还是代码问题。
    """
    started = time.perf_counter()
    try:
        result = action(**kwargs)
        if not isinstance(result, PublishResult):
            result = PublishResult(status=PUBLISH_FAILED, message=f"{label}没有返回结果")
    except Exception as exc:  # noqa: BLE001 —— 单渠道失败不能中断整轮运行
        result = PublishResult(
            status=PUBLISH_FAILED,
            message=f"{label}执行失败：{type(exc).__name__}: {exc}",
        )
    result.latency_ms = elapsed_ms(started)
    return result


def as_text(value: Any) -> str:
    """把数据库里可能为 None 的字段压成去空白的字符串。"""
    return "" if value is None else str(value).strip()


def safe_url(value: Any) -> str:
    """只放行 http/https 绝对地址，其余返回空串，挡住 javascript: 之类的注入。"""
    text = as_text(value)
    if not text:
        return ""
    try:
        parts = urlsplit(text)
    except ValueError:
        return ""
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return ""
    return text


def relative_path(path: Path) -> str:
    """面板展示用的相对路径；落在项目根目录外时退回绝对路径。"""
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except (OSError, ValueError):
        return str(path)


class BasePublisher:
    """把「记耗时 + 兜异常」收在一处，子类只写 _execute。"""

    name: str = ""
    label: str = ""
    requires: list[str] = []
    platforms: list[str] = []

    def supports(self, platform: str) -> bool:
        return platform in self.platforms

    def publish(
        self,
        *,
        draft: dict[str, Any],
        resource: dict[str, Any] | None,
        settings: Settings,
    ) -> PublishResult:
        return timed(
            self._execute,
            label=self.label or self.name,
            draft=draft,
            resource=resource,
            settings=settings,
        )

    def _execute(
        self,
        *,
        draft: dict[str, Any],
        resource: dict[str, Any] | None,
        settings: Settings,
    ) -> PublishResult:
        raise NotImplementedError("渠道必须实现 _execute")
