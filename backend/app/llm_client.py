"""OpenAI 兼容接口的薄封装。

只读取 choices[0].message.content 和用量；不读取、返回或记录 reasoning_content。
日志只记录状态码、耗时和异常类型，不记录密钥、问题或资料内容。
"""

import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChatResult:
    content: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class LLMError(Exception):
    """模型调用失败。不携带响应内容。"""


class ChatModel(Protocol):
    model: str

    @property
    def enabled(self) -> bool: ...

    def chat(self, messages: Sequence[dict[str, str]]) -> ChatResult: ...


def _token_count(usage: object, name: str) -> int | None:
    value = usage.get(name) if isinstance(usage, dict) else None
    return value if isinstance(value, int) else None


class LLMClient:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self._settings = settings
        self._transport = transport
        self.model = settings.llm_model

    @property
    def enabled(self) -> bool:
        return bool(self._settings.llm_api_key.get_secret_value().strip())

    def chat(self, messages: Sequence[dict[str, str]]) -> ChatResult:
        if not self.enabled:
            raise LLMError("not configured")
        settings = self._settings
        body = {
            "model": settings.llm_model,
            "messages": list(messages),
            "max_tokens": settings.llm_max_tokens,
        }
        if settings.llm_reasoning_effort:
            body["reasoning_effort"] = settings.llm_reasoning_effort
        started = time.monotonic()
        status = None
        try:
            with httpx.Client(
                timeout=settings.llm_timeout_seconds, transport=self._transport
            ) as client:
                response = client.post(
                    f"{settings.llm_base_url.rstrip('/')}/chat/completions",
                    json=body,
                    headers={"Authorization": f"Bearer {settings.llm_api_key.get_secret_value()}"},
                )
            status = response.status_code
            if status != 200:
                raise LLMError("bad status")
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise LLMError("empty content")
            usage = data.get("usage")
            return ChatResult(
                content.strip(),
                _token_count(usage, "prompt_tokens"),
                _token_count(usage, "completion_tokens"),
            )
        except Exception as exc:
            logger.error(
                "模型调用失败：status=%s elapsed_ms=%d error=%s",
                status,
                (time.monotonic() - started) * 1000,
                type(exc).__name__,
            )
            # 断开异常链，避免上层连同请求或响应内容一起打印
            raise LLMError(type(exc).__name__) from None
