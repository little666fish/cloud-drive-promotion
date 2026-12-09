"""生成流水线：匹配、写作、配图。"""

from __future__ import annotations

from .matcher import best_match
from .writer import DraftContent, write_draft

__all__ = ["DraftContent", "best_match", "write_draft"]
