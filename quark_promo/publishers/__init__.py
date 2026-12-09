"""投放渠道层。

对外只暴露注册表与协议：runner 按名称取渠道、按平台判断能否承接，
api 用 channel_infos 渲染渠道开关面板。
"""

from .base import Publisher, PublishResult
from .registry import PUBLISHERS, channel_infos, enabled, get

__all__ = ["PUBLISHERS", "Publisher", "PublishResult", "channel_infos", "enabled", "get"]
