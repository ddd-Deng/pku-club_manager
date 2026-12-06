"""测试用的假模型，不发起任何网络请求。"""

import asyncio
import json

import httpx

from app.config import Settings
from app.llm_client import ChatResult, LLMClient, LLMError, StreamChunk


class FakeLLM:
    model = "fake-model"

    def __init__(
        self,
        answer: str = "假回答",
        enabled: bool = True,
        error: bool = False,
        *,
        pieces: list[str] | None = None,
        finish_reason: str | None = "stop",
        delay: float = 0,
        fail_after: int | None = None,
        stall_after: int | None = None,
        on_stream=None,
    ):
        self.answer, self.enabled, self.error = answer, enabled, error
        # 流式：pieces 为空时把 answer 每 3 个字切一段；fail_after=n 表示送出 n 段后失败；
        # stall_after=n 表示送出 n 段后一直等待（模拟上游迟迟不再出字，直到被取消）
        self.pieces, self.finish_reason, self.delay = pieces, finish_reason, delay
        self.fail_after, self.stall_after, self.on_stream = fail_after, stall_after, on_stream
        self.calls: list[list[dict]] = []
        self.stream_started = self.stream_closed = False

    def chat(self, messages):
        self.calls.append(list(messages))
        if self.error:
            raise LLMError("fake failure")
        return ChatResult(self.answer, 11, 7)

    async def stream(self, messages):
        self.calls.append(list(messages))
        self.stream_started = True
        if self.on_stream:
            self.on_stream()
        if self.error:
            raise LLMError("fake failure")
        try:
            for index, piece in enumerate(self.pieces or _split(self.answer)):
                if self.fail_after == index:
                    raise LLMError("fake mid-stream failure")
                if self.stall_after == index:
                    await asyncio.sleep(3600)
                if self.delay:
                    await asyncio.sleep(self.delay)
                yield StreamChunk(piece)
            if self.stall_after is not None and self.stall_after >= len(
                self.pieces or _split(self.answer)
            ):
                await asyncio.sleep(3600)
            yield StreamChunk("", 11, 7, self.finish_reason)
        finally:
            self.stream_closed = True


def llm_settings(**overrides) -> Settings:
    values = {
        "llm_base_url": "https://llm.invalid/v1",
        "llm_api_key": "fake-key-for-test",
        "llm_model": "fake-model",
        **overrides,
    }
    return Settings(_env_file=None, **values)


def mock_client(handler, **overrides) -> tuple[LLMClient, list[httpx.Request]]:
    """真实的 LLMClient，HTTP 层换成内存假实现。"""
    requests: list[httpx.Request] = []

    def record(request):
        requests.append(request)
        return handler(request)

    return LLMClient(llm_settings(**overrides), transport=httpx.MockTransport(record)), requests


def completion(content, reasoning: str | None = None, **extra) -> httpx.Response:
    message = {"role": "assistant", "content": content}
    if reasoning is not None:
        message["reasoning_content"] = reasoning
    body = {
        "choices": [{"message": message}],
        "usage": {"prompt_tokens": 20, "completion_tokens": 9},
        **extra,
    }
    return httpx.Response(200, content=json.dumps(body, ensure_ascii=False).encode())


def _split(answer: str, size: int = 3) -> list[str]:
    return [answer[i : i + size] for i in range(0, len(answer), size)]
