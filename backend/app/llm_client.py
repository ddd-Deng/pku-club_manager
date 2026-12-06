"""OpenAI 兼容接口的薄封装。

非流式只读取 choices[0].message.content 和用量；流式只读取 choices[0].delta.content、
finish_reason 和用量。任何情况下都不读取、返回或记录 reasoning_content。
日志只记录状态码、耗时和异常类型，不记录密钥、问题或资料内容。
"""

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator, Sequence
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


@dataclass(frozen=True)
class StreamChunk:
    """流式的一个片段。文字片段只有 text；结尾片段带用量和结束原因（上游没给就是 None）。"""

    text: str = ""
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    finish_reason: str | None = None


def is_truncated(finish_reason: str | None) -> bool:
    """正常结束（stop）或上游没有给出原因时为 False；length 等其他原因表示回答可能不完整。"""
    return finish_reason not in (None, "stop")


class LLMError(Exception):
    """模型调用失败。不携带响应内容。"""


class ChatModel(Protocol):
    model: str

    @property
    def enabled(self) -> bool: ...

    def chat(self, messages: Sequence[dict[str, str]]) -> ChatResult: ...

    def stream(self, messages: Sequence[dict[str, str]]) -> AsyncIterator[StreamChunk]: ...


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

    def _body(self, messages: Sequence[dict[str, str]]) -> dict:
        settings = self._settings
        body: dict = {
            "model": settings.llm_model,
            "messages": list(messages),
            "max_tokens": settings.llm_max_tokens,
        }
        if settings.llm_reasoning_effort:
            body["reasoning_effort"] = settings.llm_reasoning_effort
        return body

    def chat(self, messages: Sequence[dict[str, str]]) -> ChatResult:
        if not self.enabled:
            raise LLMError("not configured")
        settings = self._settings
        body = self._body(messages)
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

    async def stream(self, messages: Sequence[dict[str, str]]) -> AsyncIterator[StreamChunk]:
        """流式调用：依次产出文字片段，最后产出一个带用量和结束原因的结尾片段。

        不发送 stream_options：上游是否支持未确认，用量只从任何带 usage 的数据块里读取，
        读不到就是 None。单次读取超时用 llm_timeout_seconds，总时长上限为 llm_stream_max_seconds。
        所有失败统一为 LLMError；GeneratorExit 与取消不拦截，退出时关闭上游连接。
        """
        if not self.enabled:
            raise LLMError("not configured")
        settings = self._settings
        body = {**self._body(messages), "stream": True}
        started = time.monotonic()
        status = None
        try:
            async with (
                asyncio.timeout(settings.llm_stream_max_seconds),
                httpx.AsyncClient(
                    timeout=settings.llm_timeout_seconds, transport=self._transport
                ) as client,
                client.stream(
                    "POST",
                    f"{settings.llm_base_url.rstrip('/')}/chat/completions",
                    json=body,
                    headers={"Authorization": f"Bearer {settings.llm_api_key.get_secret_value()}"},
                ) as response,
            ):
                status = response.status_code
                if status != 200:
                    raise LLMError("bad status")
                has_text, finish, ended = False, None, False
                prompt_tokens = completion_tokens = None
                async for line in response.aiter_lines():
                    line = line.strip()
                    if not line.startswith("data:"):  # 空行与以冒号开头的注释行
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        ended = True
                        break
                    data = json.loads(payload)
                    usage = data.get("usage") if isinstance(data, dict) else None
                    given = _token_count(usage, "prompt_tokens")
                    prompt_tokens = prompt_tokens if given is None else given
                    given = _token_count(usage, "completion_tokens")
                    completion_tokens = completion_tokens if given is None else given
                    choices = data.get("choices") if isinstance(data, dict) else None
                    choice = choices[0] if isinstance(choices, list) and choices else None
                    if not isinstance(choice, dict):
                        continue
                    if isinstance(choice.get("finish_reason"), str):
                        finish = choice["finish_reason"]
                    delta = choice.get("delta")
                    text = delta.get("content") if isinstance(delta, dict) else None
                    if isinstance(text, str) and text:
                        has_text = has_text or bool(text.strip())
                        yield StreamChunk(text)
                if not has_text:
                    raise LLMError("empty content")
                if not (ended or finish):
                    raise LLMError("incomplete stream")
                yield StreamChunk("", prompt_tokens, completion_tokens, finish)
        except Exception as exc:
            logger.error(
                "模型流式调用失败：status=%s elapsed_ms=%d error=%s",
                status,
                (time.monotonic() - started) * 1000,
                type(exc).__name__,
            )
            raise LLMError(type(exc).__name__) from None
