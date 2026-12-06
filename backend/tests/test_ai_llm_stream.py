"""llm_client 的流式调用：全部用内存假上游，不发起网络请求。"""

import asyncio
import json
import logging

import httpx
import pytest

from app.llm_client import LLMClient, LLMError, StreamChunk, is_truncated
from tests.fake_llm import llm_settings, mock_client

MESSAGES = [{"role": "user", "content": "你好"}]


def event(delta=None, finish=None, usage=None, **extra) -> str:
    choice = {"delta": delta or {}}
    if finish is not None:
        choice["finish_reason"] = finish
    body = {"choices": [choice], **extra}
    if usage is not None:
        body["usage"] = usage
    return f"data: {json.dumps(body, ensure_ascii=False)}\n\n"


def sse(*parts: str, done: bool = True) -> bytes:
    return ("".join(parts) + ("data: [DONE]\n\n" if done else "")).encode()


def reply(*parts: str, done: bool = True, status: int = 200) -> httpx.Response:
    return httpx.Response(status, content=sse(*parts, done=done))


class Pieces(httpx.AsyncByteStream):
    """按给定的字节块逐个送出，可在任意位置切开；记录是否被关闭。"""

    def __init__(self, pieces, delay: float = 0):
        self.pieces, self.delay, self.closed = pieces, delay, False

    async def __aiter__(self):
        for piece in self.pieces:
            if self.delay:
                await asyncio.sleep(self.delay)
            yield piece

    async def aclose(self):
        self.closed = True


async def collect(client: LLMClient) -> list[StreamChunk]:
    return [chunk async for chunk in client.stream(MESSAGES)]


def run(client: LLMClient) -> list[StreamChunk]:
    return asyncio.run(collect(client))


def test_request_is_openai_compatible_streaming_without_stream_options():
    client, requests = mock_client(lambda r: reply(event({"content": "好"}, "stop")))
    run(client)
    body = json.loads(requests[0].content)
    assert body["stream"] is True and "stream_options" not in body
    assert body["model"] == "fake-model" and body["messages"] == MESSAGES
    assert set(body) <= {"model", "messages", "max_tokens", "reasoning_effort", "stream"}
    assert requests[0].headers["authorization"] == "Bearer fake-key-for-test"
    assert requests[0].url.path.endswith("/chat/completions")


def test_text_chunks_then_a_closing_chunk_with_usage_and_finish_reason():
    client, _ = mock_client(
        lambda r: reply(
            event({"content": "社团"}),
            event({"content": "例会"}),
            event({}, "stop", {"prompt_tokens": 30, "completion_tokens": 8}),
        )
    )
    chunks = run(client)
    assert [c.text for c in chunks] == ["社团", "例会", ""]
    assert chunks[-1] == StreamChunk("", 30, 8, "stop")


def test_missing_usage_is_none_not_guessed():
    client, _ = mock_client(lambda r: reply(event({"content": "好"}, "stop")))
    last = run(client)[-1]
    assert last.prompt_tokens is None and last.completion_tokens is None


def test_usage_in_a_separate_trailing_chunk_is_read():
    usage = {"choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 0}}
    client, _ = mock_client(
        lambda r: reply(event({"content": "好"}, "stop"), f"data: {json.dumps(usage)}\n\n")
    )
    last = run(client)[-1]
    assert (last.prompt_tokens, last.completion_tokens) == (5, 0)


def test_reasoning_content_is_never_yielded_or_logged(caplog):
    secret = "绝密思考过程"
    client, _ = mock_client(
        lambda r: reply(
            event({"reasoning_content": secret}),
            event({"reasoning_content": secret, "content": "答案"}),
            event({"reasoning_content": secret}, "stop"),
        )
    )
    with caplog.at_level(logging.DEBUG):
        chunks = run(client)
    assert "".join(c.text for c in chunks) == "答案"
    assert secret not in repr(chunks) and secret not in caplog.text


def test_only_reasoning_without_content_is_a_failure():
    client, _ = mock_client(lambda r: reply(event({"reasoning_content": "想"}, "stop")))
    with pytest.raises(LLMError):
        run(client)


@pytest.mark.parametrize("reason", ["sensitive", "network_error", "length", "stop"])
def test_empty_content_is_a_failure_whatever_the_finish_reason(reason):
    client, _ = mock_client(lambda r: reply(event({"content": ""}, reason)))
    with pytest.raises(LLMError):
        run(client)


def test_finish_reason_length_is_passed_on_and_counts_as_truncated():
    client, _ = mock_client(lambda r: reply(event({"content": "半句"}, "length")))
    assert run(client)[-1].finish_reason == "length"
    assert is_truncated("length") and is_truncated("sensitive")
    assert not is_truncated("stop") and not is_truncated(None)


def test_body_split_inside_a_line_and_a_multibyte_character():
    raw = sse(event({"content": "社团例会"}), event({"content": "每周三"}, "stop"))
    cut = raw.index("会".encode()) + 1  # 落在“会”的三个字节中间
    stream = Pieces([raw[:5], raw[5:cut], raw[cut:-3], raw[-3:]])
    client, _ = mock_client(lambda r: httpx.Response(200, stream=stream))
    assert "".join(c.text for c in run(client)) == "社团例会每周三"


def test_comment_lines_crlf_and_blank_lines_are_ignored():
    text = ": ping\r\n\r\n" + event({"content": "好"}).replace("\n", "\r\n") + "data: [DONE]\r\n"
    client, _ = mock_client(lambda r: httpx.Response(200, content=text.encode()))
    assert [c.text for c in run(client)] == ["好", ""]


def test_done_marker_is_optional_when_finish_reason_arrived():
    client, _ = mock_client(lambda r: reply(event({"content": "好"}, "stop"), done=False))
    assert run(client)[0].text == "好"


def test_stream_that_just_stops_is_incomplete():
    client, _ = mock_client(lambda r: reply(event({"content": "好"}), done=False))
    with pytest.raises(LLMError):
        run(client)


def test_text_arrives_before_the_stream_ends():
    """按到达顺序产出，而不是等全部读完再一起产出。"""
    stream = Pieces([event({"content": "一"}).encode(), event({"content": "二"}, "stop").encode()])
    client, _ = mock_client(lambda r: httpx.Response(200, stream=stream))

    async def first():
        gen = client.stream(MESSAGES)
        chunk = await anext(gen)
        await gen.aclose()
        return chunk

    assert asyncio.run(first()).text == "一"
    assert stream.closed


@pytest.mark.parametrize("status", [400, 401, 429, 500])
def test_bad_status_is_an_error_and_logs_metadata_only(status, caplog):
    body = '{"error":{"message":"含密钥 fake-key-for-test 与问题内容"}}'
    client, _ = mock_client(lambda r: httpx.Response(status, content=body.encode()))
    with caplog.at_level(logging.DEBUG), pytest.raises(LLMError) as raised:
        run(client)
    assert raised.value.__cause__ is None
    assert f"status={status}" in caplog.text
    assert "fake-key-for-test" not in caplog.text and "问题内容" not in caplog.text


def test_invalid_json_and_transport_errors_become_llm_error(caplog):
    client, _ = mock_client(lambda r: httpx.Response(200, content=b"data: {broken\n\n"))
    with pytest.raises(LLMError):
        run(client)

    def boom(request):
        raise httpx.ReadTimeout("read timed out", request=request)

    client, _ = mock_client(boom)
    with caplog.at_level(logging.DEBUG), pytest.raises(LLMError):
        run(client)
    assert "ReadTimeout" in caplog.text


def test_error_in_the_middle_of_the_stream_is_reported_after_the_text_seen_so_far():
    class Breaking(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield event({"content": "前半"}).encode()
            raise httpx.ReadError("连接断开")

    client, _ = mock_client(lambda r: httpx.Response(200, stream=Breaking()))
    seen = []

    async def go():
        async for chunk in client.stream(MESSAGES):
            seen.append(chunk.text)

    with pytest.raises(LLMError):
        asyncio.run(go())
    assert seen == ["前半"]


def test_total_time_is_capped():
    stream = Pieces([event({"content": "慢"}).encode()] * 5, delay=0.05)
    client, _ = mock_client(
        lambda r: httpx.Response(200, stream=stream), llm_stream_max_seconds=0.08
    )
    with pytest.raises(LLMError):
        run(client)
    assert stream.closed


def test_without_api_key_nothing_is_sent():
    def unexpected(request):
        raise AssertionError("不应发出请求")

    client = LLMClient(llm_settings(llm_api_key=""), transport=httpx.MockTransport(unexpected))
    with pytest.raises(LLMError):
        run(client)
