"""渠道注册表：名称 -> 单例，runner 与 /api/channels 都从这里取。

实例是进程级共享的（公众号 token 缓存依赖这一点），所以不要在调用处新建渠道对象。
"""

from __future__ import annotations

from typing import Any

from ..config import Settings
from .base import Publisher
from .export import ExportPublisher
from .local_site import LocalSitePublisher
from .webhook import WebhookPublisher
from .wechat_mp import WeChatMPPublisher

PUBLISHERS: dict[str, Publisher] = {
    publisher.name: publisher
    for publisher in (
        LocalSitePublisher(),
        ExportPublisher(),
        WebhookPublisher(),
        WeChatMPPublisher(),
    )
}


def get(name: str) -> Publisher | None:
    return PUBLISHERS.get((name or "").strip())


def enabled(settings: Settings) -> list[Publisher]:
    return [publisher for publisher in PUBLISHERS.values() if settings.channel_enabled(publisher.name)]


def channel_infos(settings: Settings) -> list[dict[str, Any]]:
    """面板用的渠道清单，顺序与 PUBLISHERS 定义一致。"""
    return [
        {
            "name": publisher.name,
            "label": publisher.label,
            "enabled": settings.channel_enabled(publisher.name),
            "requires": list(publisher.requires),
            "platforms": list(publisher.platforms),
        }
        for publisher in PUBLISHERS.values()
    ]
