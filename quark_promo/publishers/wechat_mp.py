"""公众号渠道：走官方 draft/add 接口建草稿，到后台人工点发布。

access_token 缓存在实例内并提前 300 秒过期，避免每份稿件都去换一次 token。
整段链路只做「建草稿」，不碰群发接口，账号风险最低。
"""

from __future__ import annotations

import re
import time
from html import escape
from pathlib import Path
from typing import Any

import httpx

from ..config import ROOT, Settings
from ..models import (
    CHANNEL_LABELS,
    PUBLISH_FAILED,
    PUBLISH_SUCCESS,
    PublishResult,
)
from .base import BasePublisher, as_text, safe_url

_API = "https://api.weixin.qq.com/cgi-bin"
_TOKEN_MARGIN = 300.0  # 提前 5 分钟作废，网络抖动时不会拿到临界 token
_TIMEOUT = 20.0
_DIGEST_CHARS = 54
_MAX_TITLE = 64  # 公众号标题硬上限，超了接口直接拒

_PARAGRAPH = re.compile(r"\n\s*\n+")
_LINK = re.compile(r"https?://[^\s<>\"'）)】\]，。、；：！？]+")
_TRAILING = ".,;:!?，。、；：！？"
_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


class WeChatError(RuntimeError):
    """微信接口的业务错误：errcode 非 0，或响应根本没法解析。"""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"errcode={code} errmsg={message or '（空）'}")
        self.code = code
        self.errmsg = message


class WeChatMPPublisher(BasePublisher):
    name = "wechat_mp"
    label = CHANNEL_LABELS["wechat_mp"]
    requires = ["appid / secret", "公众号 IP 白名单"]
    platforms = ["wechat_mp"]

    def __init__(self) -> None:
        self._token = ""
        self._token_key: tuple[str, str] = ("", "")
        self._token_expire_at = 0.0

    def _execute(
        self,
        *,
        draft: dict[str, Any],
        resource: dict[str, Any] | None,
        settings: Settings,
    ) -> PublishResult:
        cfg = settings.channel(self.name)
        appid = as_text(cfg.get("appid"))
        secret = as_text(cfg.get("secret"))
        if not appid or not secret:
            return PublishResult(status=PUBLISH_FAILED, message="未配置公众号 appid/secret")

        try:
            with httpx.Client(timeout=_TIMEOUT) as client:
                token = self._access_token(client, appid, secret)
                thumb = self._upload_card(client, token, draft)
                response = client.post(
                    f"{_API}/draft/add",
                    params={"access_token": token},
                    json={"articles": [_article(draft, cfg, thumb)]},
                )
                data = _json(response)
                _check(data)
        except WeChatError as exc:
            return PublishResult(status=PUBLISH_FAILED, message=f"公众号接口拒绝：{exc}")
        except httpx.HTTPError as exc:
            return PublishResult(
                status=PUBLISH_FAILED,
                message=f"请求公众号接口失败：{type(exc).__name__}",
            )

        media_id = data.get("media_id")
        if not isinstance(media_id, str) or not media_id.strip():
            return PublishResult(status=PUBLISH_FAILED, message="微信未返回草稿 media_id，请先核对草稿箱再重试")
        return PublishResult(
            status=PUBLISH_SUCCESS,
            target=f"draft:{media_id}",
            url="https://mp.weixin.qq.com/",
            message="已写入公众号草稿箱，请到后台确认发布",
        )

    def read_draft(self, settings: Settings, media_id: str) -> dict[str, Any]:
        """按创建回执读取单篇草稿，读取失败时调用方不应重发。"""
        cfg = settings.channel(self.name)
        try:
            with httpx.Client(timeout=_TIMEOUT) as client:
                token = self._access_token(client, as_text(cfg.get("appid")), as_text(cfg.get("secret")))
                data = _json(client.post(
                    f"{_API}/draft/get",
                    params={"access_token": token},
                    json={"media_id": media_id},
                ))
        except httpx.HTTPError as exc:
            raise WeChatError(0, f"读取草稿失败：{type(exc).__name__}") from exc
        _check(data)
        articles = data.get("news_item")
        if not isinstance(articles, list) or len(articles) != 1 or not isinstance(articles[0], dict):
            raise WeChatError(0, "未读到单篇图文草稿")
        return articles[0]

    # ------------------------------------------------------------ token

    def _access_token(self, client: httpx.Client, appid: str, secret: str) -> str:
        key = (appid, secret)
        if self._token and self._token_key == key and time.monotonic() < self._token_expire_at:
            return self._token
        response = client.get(
            f"{_API}/token",
            params={"grant_type": "client_credential", "appid": appid, "secret": secret},
        )
        data = _json(response)
        try:
            _check(data)
        except WeChatError:
            # 换 token 失败时清掉旧缓存，下一轮重新走完整流程。
            self._token = ""
            self._token_expire_at = 0.0
            raise
        token = as_text(data.get("access_token"))
        if not token:
            raise WeChatError(0, "响应里没有 access_token")
        expires_in = _number(data.get("expires_in"), 7200.0)
        # 官方给 7200 秒，提前 300 秒作废；expires_in 偏小时至少留 60 秒。
        self._token = token
        self._token_key = key
        self._token_expire_at = time.monotonic() + max(60.0, expires_in - _TOKEN_MARGIN)
        return token

    # ------------------------------------------------------------ 图片

    def _upload_card(self, client: httpx.Client, token: str, draft: dict[str, Any]) -> str:
        path = _image_path(draft)
        if path is None:
            raise WeChatError(0, "缺少公众号封面，请检查卡片图")
        try:
            content = path.read_bytes()
        except OSError as exc:
            raise WeChatError(0, f"读取卡片图失败：{exc}") from exc
        mime = _MIME.get(path.suffix.lower(), "image/png")
        response = client.post(
            f"{_API}/material/add_material",
            params={"access_token": token, "type": "image"},
            files={"media": (path.name, content, mime)},
        )
        data = _json(response)
        _check(data)
        media_id = as_text(data.get("media_id"))
        if not media_id:
            raise WeChatError(0, "图片上传没有返回 media_id")
        return media_id


# ---------------------------------------------------------------- 组装


def _article(
    draft: dict[str, Any],
    cfg: dict[str, Any],
    thumb: str,
) -> dict[str, Any]:
    body = as_text(draft.get("body"))
    article: dict[str, Any] = {
        "title": (as_text(draft.get("title")) or "未命名稿件")[:_MAX_TITLE],
        "author": as_text(cfg.get("author")),
        "digest": _digest(body),
        "content": _content_html(body),
        "need_open_comment": 0,
        "only_fans_can_comment": 0,
    }
    if thumb:
        article["thumb_media_id"] = thumb
    return article


def _digest(body: str) -> str:
    return re.sub(r"\s+", " ", body).strip()[:_DIGEST_CHARS]


def _content_html(body: str) -> str:
    """按空行拆段，逐段转义后包 <p>，段内换行保留成 <br/>。"""
    blocks = [block.strip() for block in _PARAGRAPH.split(body) if block.strip()]
    if not blocks:
        return "<p></p>"
    parts = []
    for block in blocks:
        text = escape(block).replace("\n", "<br/>")
        parts.append(f"<p>{_linkify(text)}</p>")
    return "".join(parts)


def _linkify(text: str) -> str:
    """把已经转义过的纯文本里的 http(s) 地址换成可点击链接。"""

    def replace(match: re.Match[str]) -> str:
        raw = match.group(0)
        url = raw.rstrip(_TRAILING)
        if not safe_url(url):
            return raw
        rest = raw[len(url) :]
        return f'<a href="{url}">{url}</a>{rest}'

    return _LINK.sub(replace, text)


# ---------------------------------------------------------------- 工具


def _json(response: httpx.Response) -> dict[str, Any]:
    if not response.is_success:
        raise WeChatError(0, f"HTTP {response.status_code}")
    try:
        data = response.json()
    except ValueError as exc:
        raise WeChatError(0, f"HTTP {response.status_code} 返回非 JSON") from exc
    if not isinstance(data, dict):
        raise WeChatError(0, f"HTTP {response.status_code} 返回格式异常")
    return data


def _check(data: dict[str, Any]) -> None:
    code = int(_number(data.get("errcode"), 0.0))
    if code:
        raise WeChatError(code, as_text(data.get("errmsg")))


def _number(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _image_path(draft: dict[str, Any]) -> Path | None:
    raw = as_text(draft.get("image_path"))
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = ROOT / path
    return path if path.is_file() else None
