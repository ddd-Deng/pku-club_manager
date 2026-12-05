"""上传请求体大小限制：必须在读取、解析请求体和鉴权之前生效。不需要数据库。"""

import asyncio
import json
import socket
import threading
import time

import pytest
import uvicorn
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app.config import Settings
from app.documents import MAX_BYTES
from app.main import create_app
from app.upload_limit import UploadSizeLimit

PATH = "/api/kb/documents"
OVERHEAD = 64 * 1024
LIMIT = MAX_BYTES + OVERHEAD


class NoDatabase:
    """鉴权需要查库；超限请求一旦走到鉴权就会失败。"""

    def __call__(self):
        raise AssertionError("超限请求不应访问数据库")

    begin = __call__


def build_app():
    settings = Settings(_env_file=None, token_secret="test-secret-" * 4)
    return create_app(settings, sessions=NoDatabase(), run_jobs=False)


def header_pairs(headers):
    """接受字典，或用于构造重复请求头的 (名, 值) 列表。"""
    return headers.items() if isinstance(headers, dict) else headers


def call(app, headers, path=PATH, method="POST"):
    """直接走 ASGI；读取请求体即视为失败。返回 (HTTP 状态, 响应头, 响应体)。"""
    sent = []

    async def receive():
        raise AssertionError("超限请求的请求体被读取了")

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(k.lower().encode(), v.encode()) for k, v in header_pairs(headers)],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8000),
    }
    asyncio.run(app(scope, receive, send))
    start, *rest = sent
    body = b"".join(message.get("body", b"") for message in rest)
    return start["status"], dict(start["headers"]), json.loads(body)


MULTIPART = {"content-type": "multipart/form-data; boundary=x"}


@pytest.mark.parametrize("length", [str(LIMIT + 1), str(10**12)])
def test_oversized_unauthenticated_upload_is_rejected_before_reading_body(length):
    status, headers, body = call(build_app(), {**MULTIPART, "content-length": length})
    assert (status, body["code"], body["data"]) == (200, 1003, None)
    assert body["message"] == "文件不能超过 10MB"
    assert headers[b"connection"] == b"close"


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {"transfer-encoding": "chunked"},
        {"transfer-encoding": "chunked", "content-length": "10"},
        {"content-length": "abc"},
        {"content-length": "-1"},
    ],
    ids=["no-length", "chunked", "chunked-with-length", "not-a-number", "negative"],
)
def test_upload_without_a_trustworthy_length_is_rejected(extra):
    status, _, body = call(build_app(), {**MULTIPART, **extra})
    assert (status, body["code"]) == (200, 1003)


def test_trailing_slash_is_limited_too():
    status, _, body = call(build_app(), {"content-length": str(LIMIT + 1)}, path=PATH + "/")
    assert (status, body["code"]) == (200, 1003)


def test_rejection_keeps_cors_headers():
    origin = "http://localhost:5173"
    _, headers, _ = call(build_app(), {"origin": origin, "content-length": str(LIMIT + 1)})
    assert headers[b"access-control-allow-origin"] == origin.encode()


@pytest.mark.parametrize(
    ("method", "path", "headers"),
    [
        ("POST", PATH, {"content-length": str(LIMIT)}),
        ("GET", PATH, {}),
        ("POST", "/api/auth/login", {"transfer-encoding": "chunked"}),
    ],
    ids=["at-limit", "list", "other-route"],
)
def test_other_requests_pass_through(method, path, headers):
    reached = []

    async def inner(scope, receive, send):
        reached.append(scope["path"])

    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
    }
    asyncio.run(UploadSizeLimit(inner)(scope, None, None))
    assert reached == [path]


def test_small_request_still_reaches_authentication():
    # NoDatabase 抛出异常说明请求通过了大小限制、进入了鉴权
    with TestClient(build_app()) as client, pytest.raises(AssertionError, match="不应访问数据库"):
        client.post(PATH, files={"file": ("a.txt", b"x")}, data={"visibility": "public"})


def send_headers_only(extra: str = "", length: int = 500 * 1024 * 1024) -> bytes:
    """启动真实 uvicorn，只发送请求头、声明很大的长度但不发请求体，返回完整响应。"""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(build_app(), host="127.0.0.1", port=port, log_level="critical")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        with socket.create_connection(("127.0.0.1", port), timeout=5) as connection:
            connection.sendall(
                f"POST {PATH} HTTP/1.1\r\nHost: 127.0.0.1\r\n{extra}"
                "Content-Type: multipart/form-data; boundary=x\r\n"
                f"Content-Length: {length}\r\n\r\n".encode()
            )
            response = b""
            while chunk := connection.recv(4096):  # 服务器回应后关闭连接
                response += chunk
        return response
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_real_server_answers_from_headers_alone():
    response = send_headers_only()
    assert response.startswith(b"HTTP/1.1 200") and b'"code":1003' in response


ORIGIN = "http://localhost:5173"


def test_cors_is_outside_the_upload_limit():
    """后添加的中间件在外层，user_middleware 按由外到内排列。"""
    order = [item.cls for item in build_app().user_middleware]
    assert order == [CORSMiddleware, UploadSizeLimit]


@pytest.mark.parametrize(
    "headers",
    [{"content-length": str(10**9)}, {"content-length": "9" * 5000}, {}],
    ids=["too-large", "overlong", "no-length"],
)
def test_every_rejection_is_readable_by_an_allowed_origin(headers):
    status, response_headers, body = call(build_app(), {"origin": ORIGIN, **headers})
    assert (status, body["code"]) == (200, 1003)
    assert response_headers[b"access-control-allow-origin"] == ORIGIN.encode()


def test_rejection_does_not_open_cors_to_other_origins():
    headers = {"origin": "https://elsewhere.invalid", "content-length": str(10**9)}
    _, response_headers, body = call(build_app(), headers)
    assert body["code"] == 1003
    assert b"access-control-allow-origin" not in response_headers


def test_real_server_rejection_carries_cors_headers():
    response = send_headers_only(f"Origin: {ORIGIN}\r\n")
    head, _, body = response.partition(b"\r\n\r\n")
    assert f"access-control-allow-origin: {ORIGIN}".encode() in head.lower()
    assert b'"code":1003' in body and "文件不能超过 10MB".encode() in body


def test_preflight_for_upload_is_answered():
    with TestClient(build_app()) as client:
        response = client.options(
            PATH,
            headers={
                "Origin": ORIGIN,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ORIGIN


@pytest.mark.parametrize(
    "length",
    ["9" * 13, "9" * 5000, "0" * 12 + "10"],
    ids=["13-digits", "5000-digits", "padded-zeros"],
)
def test_overlong_content_length_is_treated_as_too_large(length):
    status, _, body = call(build_app(), {**MULTIPART, "content-length": length})
    assert (status, body["code"], body["message"]) == (200, 1003, "文件不能超过 10MB")


@pytest.mark.parametrize("length", ["-1", "-" + "9" * 5000, "10.5", "1e3", "+10", "10, 10", ""])
def test_non_integer_content_length_is_rejected(length):
    status, _, body = call(build_app(), {**MULTIPART, "content-length": length})
    assert (status, body["code"], body["message"]) == (200, 1003, "上传请求必须带有 Content-Length")


@pytest.mark.parametrize(
    "lengths", [("10", "10"), ("10", str(10**9)), (str(10**9), "10")], ids=["same", "up", "down"]
)
def test_repeated_content_length_headers_are_rejected(lengths):
    headers = [("content-length", value) for value in lengths]
    status, _, body = call(build_app(), headers)
    assert (status, body["code"], body["message"]) == (200, 1003, "上传请求必须带有 Content-Length")
