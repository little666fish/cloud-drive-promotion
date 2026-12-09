"""公开采集源。

只访问免登录的公开接口，只保留标题、短摘要和原文链接。
`registry.collect` 是上层的唯一入口。
"""

from __future__ import annotations

from .base import Source, SourceError
from .registry import collect

__all__ = ["Source", "SourceError", "collect"]
