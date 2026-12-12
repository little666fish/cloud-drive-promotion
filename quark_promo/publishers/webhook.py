"""Webhook 推送：把稿件 JSON 逐个 POST 到企微 / 飞书 / Telegram 中转或自建服务。

只接受 http/https 地址；任一地址失败整次投递记为 failed，并把首个错误带回去。
"""

from __future__ import annotations

from typing import Any

import httpx

from ..config import Settings
from ..models import (
    CHANNEL_LABELS,
    CONTENT_PLATFORMS,
    PUBLISH_FAILED,
    PUBLISH_SUCCESS,
    PublishResult,
)
from .base import BasePublisher, as_text, safe_url

_DEFAULT_TIMEOUT = 15.0
_MIN_TIMEOUT = 1.0
_MAX_TIMEOUT = 60.0


class WebhookPublisher(BasePublisher):
    name = "webhook"
    label = CHANNEL_LABELS["webhook"]
    requires = ["至少一个可访问的 Webhook 地址"]
    platforms = list(CONTENT_PLATFORMS)

    def _execute(
        self,
        *,
        draft: dict[str, Any],
        resource: dict[str, Any] | None,
        settings: Settings,
    ) -> PublishResult:
        cfg = settings.channel(self.name)
        raw_urls = _as_urls(cfg.get("urls"))
        if not raw_urls:
            return PublishResult(status=PUBLISH_FAILED, message="未配置 Webhook 地址")

        payload = _payload(draft, resource)
        timeout = _timeout(cfg.get("timeout"))
        sent: list[str] = []
        errors: list[str] = []
        # 同一地址重复配置时只推一次，避免群里出现双份。
        with httpx.Client(timeout=timeout) as client:
            for index, raw in enumerate(dict.fromkeys(raw_urls), start=1):
                label = f"Webhook #{index}"
                url = safe_url(raw)
                if not url:
                    errors.append(f"{label} 地址必须是 http/https")
                    continue
                try:
                    response = client.post(url, json=payload)
                    response.raise_for_status()
                except httpx.HTTPStatusError as exc:
                    errors.append(f"{label} 返回 HTTP {exc.response.status_code}")
                except (httpx.HTTPError, httpx.InvalidURL) as exc:
                    errors.append(f"{label} 推送失败：{type(exc).__name__}")
                else:
                    if _rejected(response):
                        errors.append(f"{label} 返回业务失败")
                    else:
                        sent.append(label)

        target = ",".join(sent)[:500]
        if errors:
            return PublishResult(
                status=PUBLISH_FAILED,
                target=target,
                message=errors[0][:500],
            )
        return PublishResult(
            status=PUBLISH_SUCCESS,
            target=target,
            message=f"已推送 {len(sent)} 个地址",
        )


def _rejected(response: httpx.Response) -> bool:
    """通用接收端可只返回 2xx，带业务状态的回执需同时检查状态。"""
    try:
        data = response.json()
    except ValueError:
        return False
    if not isinstance(data, dict):
        return False
    if data.get("ok") is False or data.get("success") is False:
        return True
    if any(key in data and str(data[key]) != "0" for key in ("errcode", "StatusCode")):
        return True
    return "code" in data and str(data["code"]) not in ("0", "200")


def _as_urls(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    return [text for text in (as_text(item) for item in value) if text]


def _timeout(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return _DEFAULT_TIMEOUT
    return min(max(number, _MIN_TIMEOUT), _MAX_TIMEOUT)


def _payload(draft: dict[str, Any], resource: dict[str, Any] | None) -> dict[str, Any]:
    res = resource or {}
    return {
        "draft_id": draft.get("id"),
        "title": as_text(draft.get("title")),
        "body": as_text(draft.get("body")),
        "hashtags": as_text(draft.get("hashtags")),
        "platform": as_text(draft.get("platform")),
        "share_url": as_text(res.get("share_url")),
        "share_code": as_text(res.get("share_code")),
        "image_path": as_text(draft.get("image_path")),
        "created_at": as_text(draft.get("created_at")),
    }
