"""测试用的假模型，不发起任何网络请求。"""

import json

import httpx

from app.config import Settings
from app.llm_client import ChatResult, LLMClient, LLMError


class FakeLLM:
    model = "fake-model"

    def __init__(self, answer: str = "假回答", enabled: bool = True, error: bool = False):
        self.answer, self.enabled, self.error = answer, enabled, error
        self.calls: list[list[dict]] = []

    def chat(self, messages):
        self.calls.append(list(messages))
        if self.error:
            raise LLMError("fake failure")
        return ChatResult(self.answer, 11, 7)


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
