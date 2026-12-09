"""OpenAI 兼容的大模型客户端（默认 DeepSeek）。

只做一件事：把 system/user 两段提示词发给 `POST {base_url}/chat/completions`，
拿回纯文本。限流、5xx、网络异常各重试一次，其余错误立刻抛 LLMError，
由 writer 决定是否降级到模板写作。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from ..config import MASK

RETRY_DELAY = 2.0
ERROR_BODY_CHARS = 200


class LLMError(RuntimeError):
    """大模型调用失败（未配置、超时、非 200、空响应）。"""


@dataclass(slots=True)
class LLMResult:
    text: str
    provider: str
    model: str


class LLMClient:
    def __init__(self, cfg: dict) -> None:
        cfg = cfg if isinstance(cfg, dict) else {}
        self.base_url = str(cfg.get("base_url") or "").strip().rstrip("/")
        self.api_key = str(cfg.get("api_key") or "").strip()
        self.model = str(cfg.get("model") or "").strip()
        self.temperature = _as_float(cfg.get("temperature"), 0.8)
        self.max_tokens = _as_int(cfg.get("max_tokens"), 1600)
        self.timeout = _as_float(cfg.get("timeout"), 90.0)
        extra = cfg.get("extra_body")
        self.extra_body: dict[str, Any] = dict(extra) if isinstance(extra, dict) else {}
        self.provider = _detect_provider(self.base_url)

    @property
    def available(self) -> bool:
        """Key 为空或被面板掩码（****）时视为未配置。"""
        return bool(self.api_key) and MASK not in self.api_key and bool(self.base_url)

    @property
    def endpoint(self) -> str:
        base = self.base_url
        if base.endswith("/chat/completions"):
            base = base[: -len("/chat/completions")]
        return f"{base}/chat/completions"

    def complete(self, system: str, user: str) -> LLMResult:
        if not self.available:
            raise LLMError("未配置可用的 API Key")
        if not self.model:
            raise LLMError("未配置模型名称")

        payload = self._payload(system, user)
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        failure: LLMError | None = None
        for attempt in range(2):
            if attempt:
                time.sleep(RETRY_DELAY)
            try:
                response = httpx.post(
                    self.endpoint,
                    json=payload,
                    headers=headers,
                    timeout=self.timeout,
                    follow_redirects=True,
                )
            except httpx.HTTPError as exc:
                failure = LLMError(f"大模型请求异常：{exc.__class__.__name__} {exc}")
                continue

            if response.status_code == 200:
                return LLMResult(
                    text=_extract_text(response),
                    provider=self.provider,
                    model=self.model,
                )
            failure = LLMError(
                f"大模型返回 HTTP {response.status_code}："
                f"{response.text[:ERROR_BODY_CHARS]}"
            )
            if not _retryable(response.status_code):
                raise failure
        raise failure or LLMError("大模型调用失败")

    def _payload(self, system: str, user: str) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        extra = dict(self.extra_body)
        if self.provider == "openai":
            # thinking 是 DeepSeek 的扩展字段，OpenAI 会直接 400。
            extra.pop("thinking", None)
        for key, value in extra.items():
            if key in ("model", "messages"):
                continue
            payload[key] = value
        return payload


def _extract_text(response: httpx.Response) -> str:
    try:
        data = response.json()
    except json.JSONDecodeError as exc:
        raise LLMError(f"大模型返回不是合法 JSON：{response.text[:ERROR_BODY_CHARS]}") from exc
    if not isinstance(data, dict):
        raise LLMError("大模型返回结构异常")
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise LLMError("大模型返回缺少 choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, list):  # 少数兼容实现把 content 拆成分段
        content = "".join(
            str(part.get("text") or "")
            for part in content
            if isinstance(part, dict)
        )
    text = str(content or "").strip()
    if not text:
        raise LLMError("大模型返回空内容")
    return text


def _detect_provider(base_url: str) -> str:
    host = urlsplit(base_url).netloc.lower()
    if "deepseek" in host:
        return "deepseek"
    if "openai" in host:
        return "openai"
    return "custom"


def _retryable(status: int) -> bool:
    return status == 429 or status >= 500


def _as_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
