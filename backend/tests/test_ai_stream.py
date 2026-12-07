"""POST /api/ai/chat/stream：事件顺序、引用行、JSON 回退、错误与断开、与 /chat 的一致性。

假模型，数据均为虚构；不联网。
"""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.common import utcnow
from app.config import Settings
from app.main import create_app
from app.models import AiAuditLog, AiConversation, AiMessage, KbChunk, KbDocument, Member
from tests.conftest import headers
from tests.fake_llm import FakeLLM, mock_client
from tests.kb_data import add_document

pytestmark = pytest.mark.mysql

NO_HIT = "抱歉，在你有权查看的资料里没有找到相关内容。可以换个问法，或直接向社团负责人询问。"
UNAVAILABLE = "AI 服务暂时不可用"
QUOTA_EXHAUSTED = "今日个人 AI 提问额度已用完，请明天再试"
CHAT_URL = "/api/ai/chat"
URL = "/api/ai/chat/stream"


@pytest.fixture(autouse=True)
def knowledge_base_only(monkeypatch):
    """只验证知识库路径：平台数据由 test_ai_platform.py 覆盖。"""
    monkeypatch.setattr("app.routes.ai.collect", lambda *args, **kwargs: [])


def make_client(sessions, llm, **settings):
    values = {"token_secret": "test-secret-" * 4, "kb_followup_max_chars": 0, **settings}
    app = create_app(Settings(_env_file=None, **values), sessions=sessions, run_jobs=False, llm=llm)
    return TestClient(app)


@pytest.fixture
def llm():
    return FakeLLM("社团例会每周三举行。\n引用:[1]")


@pytest.fixture
def library(sessions):
    with sessions.begin() as db:
        add_document(db, "open", "社团例会每周三举行 OPEN-MARK")
        add_document(db, "inner", "社团例会签到表 MEMBER-MARK", visibility="member")
        add_document(db, "duty", "社团例会值班表 OFFICER-MARK", visibility="officer")
        add_document(db, "boss", "社团例会交接表 MANAGER-MARK", visibility="manager")
        add_document(db, "far", "社团例会内部资料 OTHER-MARK", club_id="c-2", visibility="member")
    return sessions


@pytest.fixture
def client(library, llm):
    with make_client(library, llm, kb_top_k=5) as test_client:
        yield test_client


def login(client, account):
    response = client.post("/api/auth/login", json={"account": account, "password": "123456"})
    return response.json()["data"]["token"]


def post(client, token, question="社团例会时间", path=URL, **extra):
    auth = headers(token) if token else {}
    return client.post(path, headers=auth, json={"question": question, **extra})


def events_of(response) -> list[tuple[str, dict]]:
    result = []
    for block in response.text.split("\n\n"):
        block = block.strip("\n")
        if not block or block.startswith(":"):
            continue
        name, payload = block.split("\n")
        assert name.startswith("event: ") and payload.startswith("data: "), block
        result.append((name.removeprefix("event: "), json.loads(payload.removeprefix("data: "))))
    return result


def names(events):
    return [name for name, _ in events]


def deltas(events) -> str:
    return "".join(payload["text"] for name, payload in events if name == "delta")


def final(events) -> dict:
    done = [payload for name, payload in events if name == "done"]
    assert len(done) == 1, events
    return done[0]


def stream_ok(client, token, question="社团例会时间", **extra):
    response = post(client, token, question, **extra)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream"), response.text
    return response, events_of(response)


def audits(sessions):
    with sessions() as db:
        return list(db.scalars(select(AiAuditLog).where(AiAuditLog.action == "chat")))


def counts(sessions):
    with sessions() as db:
        return (
            len(db.scalars(select(AiConversation)).all()),
            len(db.scalars(select(AiMessage)).all()),
        )


# ---- 正常流程 --------------------------------------------------------------


def test_event_order_fields_headers_and_final_answer(client, sessions, llm, tokens):
    llm.pieces = ["社团例", "会每周", "三举行。", "\n引", "用:[1]"]
    response, events = stream_ok(client, tokens["student"])
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
    assert names(events)[:2] == ["status", "status"] and names(events)[-1] == "done"
    assert set(names(events)) == {"status", "delta", "done"}
    assert events[0] == ("status", {"stage": "retrieved", "docCount": 1, "platformCount": 0})
    assert events[1] == ("status", {"stage": "generating"})
    done = final(events)
    assert set(done) == {"conversationId", "answer", "references", "truncated"}
    assert done["answer"] == "社团例会每周三举行。" and done["truncated"] is False
    assert [ref["docId"] for ref in done["references"]] == ["open"]
    assert deltas(events) == done["answer"]
    for _, payload in events:
        assert "引用" not in json.dumps(payload.get("text", ""))


def test_status_events_carry_only_stage_and_counts(client, tokens):
    _, events = stream_ok(client, tokens["owner"])
    statuses = [payload for name, payload in events if name == "status"]
    for status in statuses:
        assert set(status) <= {"stage", "docCount", "platformCount"}
        assert all(isinstance(value, (str, int)) for value in status.values())
    raw = json.dumps(statuses, ensure_ascii=False)
    for secret in ("MARK", "例会", "open", "inner", ".txt"):
        assert secret not in raw


def test_turn_is_saved_once_with_one_audit_row(client, sessions, llm, tokens):
    _, events = stream_ok(client, tokens["student"])
    done = final(events)
    with sessions() as db:
        messages = list(db.scalars(select(AiMessage).order_by(AiMessage.seq)))
    assert [(m.role, m.content) for m in messages] == [
        ("user", "社团例会时间"),
        ("assistant", "社团例会每周三举行。"),
    ]
    assert messages[1].refs and messages[1].refs[0]["docId"] == "open"
    (row,) = audits(sessions)
    assert (row.status, row.error_code, row.hit_count, row.conversation_id) == (
        "ok",
        None,
        1,
        done["conversationId"],
    )
    assert (row.prompt_tokens, row.completion_tokens) == (11, 7)
    assert row.question_length == len("社团例会时间") and row.ref_doc_ids == ["open"]


def test_citation_line_never_leaks_for_any_chunking(client, llm, tokens):
    text = "社团例会每周三举行。\n引用:[1]"
    for size in (1, 2, 3, 5, 7):
        llm.pieces = [text[i : i + size] for i in range(0, len(text), size)]
        _, events = stream_ok(client, tokens["student"])
        assert "引用" not in deltas(events) and "[1]" not in deltas(events)
        assert final(events)["answer"] == "社团例会每周三举行。"


def test_text_after_the_citation_line_is_only_in_done(client, llm, tokens):
    llm.pieces = ["答案。\n", "引用:[1]", "\n多余的话"]
    _, events = stream_ok(client, tokens["student"])
    assert deltas(events) == "答案。"
    done = final(events)
    assert "引用" not in deltas(events) and done["answer"].startswith("答案。")


def test_conversation_continues_and_history_is_server_side(client, llm, tokens):
    _, events = stream_ok(client, tokens["student"], "社团例会时间")
    first = final(events)["conversationId"]
    stream_ok(client, tokens["student"], "社团例会地点", conversationId=first)
    sent = llm.calls[-1][1:-1]
    assert [m["content"] for m in sent] == ["社团例会时间", "社团例会每周三举行。"]


def test_model_saying_no_info_streams_and_has_no_references(client, sessions, llm, tokens):
    llm.answer = NO_HIT
    _, events = stream_ok(client, tokens["student"])
    done = final(events)
    assert done["answer"] == NO_HIT and done["references"] == []
    assert deltas(events) == NO_HIT
    (row,) = audits(sessions)
    assert row.status == "ok" and row.hit_count == 1
    with sessions() as db:
        assistant = db.scalars(select(AiMessage).where(AiMessage.role == "assistant")).one()
    assert assistant.refs == []


# ---- 结束原因 --------------------------------------------------------------


@pytest.mark.parametrize(
    ("reason", "truncated"),
    [("stop", False), (None, False), ("length", True), ("sensitive", True)],
)
def test_truncated_follows_the_finish_reason_and_the_answer_is_still_saved(
    client, sessions, llm, tokens, reason, truncated
):
    llm.finish_reason = reason
    _, events = stream_ok(client, tokens["student"])
    assert final(events)["truncated"] is truncated
    assert counts(sessions) == (1, 2)
    (row,) = audits(sessions)
    assert row.status == "ok"


def test_old_chat_response_has_no_new_fields(client, tokens):
    response = client.post(
        "/api/ai/chat", headers=headers(tokens["student"]), json={"question": "社团例会时间"}
    )
    assert set(response.json()["data"]) == {"conversationId", "answer", "references"}


# ---- 流开始前失败：仍是 JSON 信封 -------------------------------------------


def expect_json(response, status, code):
    assert response.headers["content-type"].startswith("application/json"), response.text
    body = response.json()
    assert (response.status_code, body["code"]) == (status, code), body
    assert "event:" not in response.text
    return body


def test_no_source_returns_json_and_saves_and_audits(client, sessions, llm, tokens):
    body = expect_json(post(client, tokens["student"], "火星基地气象"), 200, 0)
    assert body["data"]["answer"] == NO_HIT and body["data"]["references"] == []
    assert not llm.calls and not llm.stream_started
    assert counts(sessions) == (1, 2)
    (row,) = audits(sessions)
    assert (row.status, row.hit_count, row.model) == ("no_hit", 0, None)


def test_unauthenticated_unknown_conversation_and_validation_return_json(
    client, sessions, llm, tokens
):
    expect_json(post(client, None), 401, 401)
    expect_json(post(client, tokens["student"], conversationId="missing"), 200, 1404)
    expect_json(post(client, tokens["student"], clubId="c-missing"), 200, 1404)
    expect_json(post(client, tokens["student"], ""), 200, 1003)
    expect_json(post(client, tokens["student"], "问" * 501), 200, 1003)
    assert not llm.calls and counts(sessions) == (0, 0)


def test_other_users_conversation_looks_like_a_missing_one(client, sessions, llm, tokens):
    _, events = stream_ok(client, tokens["student"])
    conversation = final(events)["conversationId"]
    body = expect_json(post(client, tokens["owner"], conversationId=conversation), 200, 1404)
    assert body["message"] == "对话不存在"


def test_ai_not_enabled_returns_json_503_and_audits_once(library, tokens_for_disabled=None):
    with make_client(library, FakeLLM(enabled=False)) as plain:
        token = login(plain, "2024001")
        body = expect_json(post(plain, token), 503, 5000)
        assert body["message"] == "AI 功能暂未启用"
    (row,) = audits(library)
    assert (row.status, row.error_code) == ("error", 5000)
    assert counts(library) == (0, 0)


# ---- 流开始后失败 -----------------------------------------------------------


def test_error_before_any_text(client, sessions, llm, tokens):
    llm.error = True
    response, events = stream_ok(client, tokens["student"])
    assert names(events) == ["status", "status", "error"]
    assert events[-1] == ("error", {"code": 5000, "message": UNAVAILABLE})
    assert counts(sessions) == (0, 0)
    (row,) = audits(sessions)
    assert (row.status, row.error_code) == ("error", 5000)


def test_error_in_the_middle_keeps_nothing(client, sessions, llm, tokens):
    llm.pieces, llm.fail_after = ["社团", "例会", "每周三。"], 1
    _, events = stream_ok(client, tokens["student"])
    assert names(events) == ["status", "status", "delta", "error"]
    assert "done" not in names(events) and "例会" not in response_text(events)
    assert counts(sessions) == (0, 0)
    (row,) = audits(sessions)
    assert (row.status, row.error_code, row.hit_count) == ("error", 5000, 1)
    assert llm.stream_closed


def response_text(events):
    return json.dumps(events, ensure_ascii=False)


def test_answer_that_is_only_a_citation_line_is_an_error_event(client, sessions, llm, tokens):
    llm.pieces = ["引用:[1]"]
    _, events = stream_ok(client, tokens["student"])
    assert names(events)[-1] == "error" and "done" not in names(events)
    assert events[-1][1]["code"] == 5000
    assert counts(sessions) == (0, 0)
    assert [row.status for row in audits(sessions)] == ["error"]


def test_conversation_deleted_during_streaming_is_an_error_event(client, sessions, llm, tokens):
    _, events = stream_ok(client, tokens["student"])
    conversation = final(events)["conversationId"]

    def delete_it():
        with sessions.begin() as db:
            db.query(AiMessage).delete()
            db.query(AiConversation).delete()

    llm.on_stream = delete_it
    _, events = stream_ok(client, tokens["student"], conversationId=conversation)
    assert events[-1][0] == "error" and events[-1][1]["code"] == 1404
    assert counts(sessions) == (0, 0)
    assert len(audits(sessions)) == 2  # 第一轮成功 + 本轮失败，各一条


# ---- 数据库连接 -------------------------------------------------------------


def test_no_database_connection_is_held_while_streaming(client, sessions, llm, tokens):
    pool = sessions.kw["bind"].pool
    seen = []
    llm.on_stream = lambda: seen.append(pool.checkedout())
    llm.pieces = ["社团", "例会", "每周三。"]
    llm.delay = 0.02
    stream_ok(client, tokens["student"])
    assert seen == [0]


# ---- 两种问答共用个人额度 ----------------------------------------------------


def test_stream_is_denied_while_sync_request_holds_the_last_slot(library, tokens):
    started, release = Event(), Event()

    class HoldingLLM(FakeLLM):
        def chat(self, messages):
            started.set()
            assert release.wait(timeout=5), "同步模型调用未及时释放"
            return super().chat(messages)

    llm = HoldingLLM()
    with make_client(library, llm, llm_user_daily_limit=1) as limited:
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(post, limited, tokens["student"], path=CHAT_URL)
            try:
                assert started.wait(timeout=5), "同步问答未开始调用模型"
                _, events = stream_ok(limited, tokens["student"])
                assert events == [
                    ("status", {"stage": "retrieved", "docCount": 1, "platformCount": 0}),
                    ("error", {"code": 429, "message": QUOTA_EXHAUSTED}),
                ]
                assert not llm.stream_started and counts(library) == (0, 0)
            finally:
                release.set()
            expect_json(first.result(timeout=5), 200, 0)

        assert len(llm.calls) == 1 and counts(library) == (1, 2)
        (denied,) = [row for row in audits(library) if row.status == "denied"]
        assert (denied.error_code, denied.hit_count, denied.ref_doc_ids, denied.model) == (
            429,
            0,
            [],
            None,
        )
        _, events = stream_ok(limited, tokens["owner"])
        assert final(events)["answer"] == llm.answer


def test_failed_stream_consumes_one_slot_but_no_source_and_invalid_input_do_not(
    library, llm, tokens
):
    with make_client(library, llm, llm_user_daily_limit=1) as limited:
        token = tokens["student"]
        expect_json(post(limited, token, ""), 200, 1003)
        expect_json(post(limited, token, "火星基地气象"), 200, 0)
        assert not llm.calls

        llm.error = True
        _, events = stream_ok(limited, token)
        assert events[-1] == ("error", {"code": 5000, "message": UNAVAILABLE})
        response = expect_json(post(limited, token, path=CHAT_URL), 429, 429)
        assert response == {"code": 429, "data": None, "message": QUOTA_EXHAUSTED}
        assert len(llm.calls) == 1 and counts(library) == (1, 2)
        assert sorted((row.status, row.error_code) for row in audits(library)) == [
            ("denied", 429),
            ("error", 5000),
            ("no_hit", None),
        ]


# ---- 与 /chat 的一致性 ------------------------------------------------------


def run_mode(client, token, question, mode, **extra):
    """返回 (回答, 引用)；两种接口都按各自的响应格式解析。"""
    if mode == "chat":
        response = post(client, token, question, path="/api/ai/chat", **extra)
        data = response.json()["data"]
    else:
        response = post(client, token, question, **extra)
        data = (
            response.json()["data"]
            if response.headers["content-type"].startswith("application/json")
            else final(events_of(response))
        )
    return data


@pytest.mark.parametrize("who", ["student", "member", "officer", "owner", "admin"])
def test_same_prompt_and_references_as_chat_for_every_role(client, library, llm, tokens, who):
    token = tokens["owner" if who == "owner" else "admin" if who == "admin" else "student"]
    if who in ("member", "officer"):
        with library.begin() as db:
            db.add(Member(club_id="c-1", user_id="u-student", role=who))
    extra = {"clubId": "c-1"} if who != "admin" else {}
    results = {}
    for mode in ("chat", "stream"):
        data = run_mode(client, token, "社团例会", mode, **extra)
        results[mode] = (
            llm.calls[-1],
            data["answer"],
            [
                (ref["docId"], ref["cited"] if "cited" in ref else None)
                for ref in data["references"]
            ],
        )
    assert results["chat"] == results["stream"]


def test_admin_has_no_extra_retrieval_in_stream(client, llm, tokens):
    stream_ok(client, tokens["admin"])
    sent = str(llm.calls[-1])
    assert "OPEN-MARK" in sent
    for mark in ("MEMBER-MARK", "OFFICER-MARK", "MANAGER-MARK", "OTHER-MARK"):
        assert mark not in sent


@pytest.mark.parametrize("mode", ["chat", "stream"])
def test_history_is_cut_after_access_is_lost_in_both_modes(client, library, llm, tokens, mode):
    with library.begin() as db:
        db.add(Member(id="m-temp", club_id="c-1", user_id="u-student", role="member"))
    token = tokens["student"]
    llm.answer = "旧回答-引用了成员资料"
    llm.pieces = None
    first = run_mode(client, token, "社团例会签到", mode)
    assert "inner" in {ref["docId"] for ref in first["references"]}
    with library.begin() as db:
        db.delete(db.get(Member, "m-temp"))
    llm.answer = "新回答"
    run_mode(client, token, "社团例会时间", mode, conversationId=first["conversationId"])
    assert "旧回答" not in str(llm.calls[-1]) and len(llm.calls[-1]) == 2


@pytest.mark.parametrize("mode", ["chat", "stream"])
def test_deleted_document_drops_history_in_both_modes(client, library, llm, tokens, mode):
    with library.begin() as db:
        db.add(Member(id="m-temp", club_id="c-1", user_id="u-student", role="member"))
    token = tokens["student"]
    llm.answer = "旧回答-引用了成员资料"
    first = run_mode(client, token, "社团例会签到", mode)
    with library.begin() as db:
        from app.common import utcnow

        db.get(KbDocument, "inner").deleted_at = utcnow()
    llm.answer = "新回答"
    run_mode(client, token, "社团例会时间", mode, conversationId=first["conversationId"])
    assert "旧回答" not in str(llm.calls[-1])


def test_both_endpoints_use_the_same_prepare_step(client, tokens, monkeypatch):
    from app.routes import ai

    calls = []
    real = ai.prepare_chat

    def spy(request, payload):
        calls.append(request.url.path)
        return real(request, payload)

    monkeypatch.setattr(ai, "prepare_chat", spy)
    post(client, tokens["student"], path="/api/ai/chat")
    post(client, tokens["student"])
    assert calls == ["/api/ai/chat", "/api/ai/chat/stream"]


# ---- 真实 LLMClient + 假上游：思考内容不外泄 ----------------------------------


def sse_reply(*events: dict) -> httpx.Response:
    body = "".join(f"data: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events)
    return httpx.Response(200, content=(body + "data: [DONE]\n\n").encode())


def test_reasoning_content_never_reaches_client_database_or_audit(library, tokens_unused=None):
    secret = "绝密思考过程"
    real, requests = mock_client(
        lambda request: sse_reply(
            {"choices": [{"delta": {"reasoning_content": secret}}]},
            {"choices": [{"delta": {"content": "例会每周三。\n引用:[1]"}}]},
            {
                "choices": [{"delta": {"reasoning_content": secret}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 21, "completion_tokens": 6},
            },
        )
    )
    with make_client(library, real) as plain:
        token = login(plain, "2024001")
        response, events = stream_ok(plain, token)
    assert secret not in response.text
    assert final(events)["answer"] == "例会每周三。" and len(requests) == 1
    with library() as db:
        stored = " ".join(m.content + json.dumps(m.refs) for m in db.scalars(select(AiMessage)))
    assert secret not in stored
    (row,) = audits(library)
    assert (row.status, row.prompt_tokens, row.completion_tokens) == ("ok", 21, 6)


def test_missing_usage_is_stored_as_null(library):
    real, _ = mock_client(
        lambda request: sse_reply(
            {"choices": [{"delta": {"content": "例会每周三。"}, "finish_reason": "stop"}]}
        )
    )
    with make_client(library, real) as plain:
        stream_ok(plain, login(plain, "2024001"))
    (row,) = audits(library)
    assert (row.status, row.prompt_tokens, row.completion_tokens) == ("ok", None, None)


# ---- 心跳 ------------------------------------------------------------------


def test_heartbeat_comment_lines_are_sent_while_waiting_and_are_not_events(
    client, llm, tokens, monkeypatch
):
    monkeypatch.setattr("app.routes.ai.HEARTBEAT_SECONDS", 0.05)
    llm.pieces, llm.delay = ["社团例会", "每周三。"], 0.2
    response, events = stream_ok(client, tokens["student"])
    assert response.text.count(": ping\n\n") >= 3
    assert set(names(events)) == {"status", "delta", "done"}
    assert final(events)["answer"] == "社团例会每周三。"
    first_delta = response.text.index("event: delta")
    assert ": ping" in response.text[:first_delta]  # 还没有文字时就有心跳


# ---- 客户端断开 -------------------------------------------------------------


def scope_for(token, body: bytes, spec: str):
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": spec},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": URL,
        "raw_path": URL.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [
            (b"host", b"test"),
            (b"authorization", f"Bearer {token}".encode()),
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
        ],
        "client": ("127.0.0.1", 50000),
        "server": ("test", 80),
    }


async def drive(
    app, token, spec, *, leave_after_delta: bool, after=None, drop_status: str | None = None
) -> list[dict]:
    """直接驱动 ASGI 应用，发送进度不成功或收到第一个增量后模拟离开。"""
    body = json.dumps({"question": "社团例会时间"}).encode()
    sent: list[dict] = []
    gone = asyncio.Event()
    delivered = False

    async def receive():
        nonlocal delivered
        if not delivered:
            delivered = True
            return {"type": "http.request", "body": body, "more_body": False}
        await gone.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        chunk = message.get("body", b"")
        if (gone.is_set() and spec == "2.4") or (
            drop_status and f'"stage": "{drop_status}"'.encode() in chunk
        ):
            raise OSError("client gone")
        sent.append(message)
        if leave_after_delta and b"event: delta" in chunk:
            gone.set()

    try:
        await asyncio.wait_for(app(scope_for(token, body, spec), receive, send), 10)
    except OSError:
        pass
    except Exception as error:  # Starlette 以 ClientDisconnect 表示客户端离开
        assert type(error).__name__ == "ClientDisconnect", error
    if after:
        after()  # 应用调用刚返回、事件循环还没收尾遗留的异步生成器时就检查
    return sent


@pytest.mark.parametrize("spec", ["2.3", "2.4"])
def test_client_disconnect_saves_nothing_audits_once_and_closes_upstream(
    client, sessions, llm, tokens, spec
):
    llm.pieces, llm.stall_after = ["社团例会", "每周三。"], 1
    at_return = {}

    def snapshot():
        at_return["audits"] = len(audits(sessions))
        at_return["closed"] = llm.stream_closed

    sent = asyncio.run(
        drive(client.app, tokens["student"], spec, leave_after_delta=True, after=snapshot)
    )
    # 断开后立刻收尾，不依赖垃圾回收或事件循环关闭时才补做
    assert at_return == {"audits": 1, "closed": True}
    assert b"event: delta" in b"".join(m.get("body", b"") for m in sent)
    assert b"event: done" not in b"".join(m.get("body", b"") for m in sent)
    assert counts(sessions) == (0, 0)
    (row,) = audits(sessions)
    assert (row.status, row.error_code, row.hit_count) == ("error", 499, 1)
    assert row.prompt_tokens is None and row.completion_tokens is None
    assert llm.stream_closed


@pytest.mark.parametrize("disconnect_at", ["retrieved", "generating", "delta"])
def test_stream_disconnect_costs_quota_only_after_admission(library, llm, tokens, disconnect_at):
    llm.pieces, llm.stall_after = ["社团例会", "每周三。"], 1
    token = tokens["student"]
    started = disconnect_at == "delta"
    with make_client(library, llm, llm_user_daily_limit=1) as limited:
        asyncio.run(
            drive(
                limited.app,
                token,
                "2.4",
                leave_after_delta=started,
                drop_status=None if started else disconnect_at,
            )
        )
        assert counts(library) == (0, 0)
        assert llm.stream_started is started
        (row,) = audits(library)
        assert (row.status, row.error_code) == ("error", 499)
        assert (row.hit_count, row.ref_doc_ids, row.model) == (
            (1, ["open"], llm.model) if started else (0, [], None)
        )
        assert llm.stream_closed is started
        response = post(limited, token, path=CHAT_URL)
        if disconnect_at == "retrieved":
            expect_json(response, 200, 0)
        else:
            expect_json(response, 429, 429)
        assert len(llm.calls) == (0 if disconnect_at == "generating" else 1)


def test_full_stream_driven_directly_ends_with_done_and_one_audit(client, sessions, llm, tokens):
    sent = asyncio.run(drive(client.app, tokens["student"], "2.3", leave_after_delta=False))
    text = b"".join(m.get("body", b"") for m in sent).decode()
    assert text.rstrip().endswith("}") and "event: done" in text
    assert [row.status for row in audits(sessions)] == ["ok"] and counts(sessions) == (1, 2)


def attachment_answer(response):
    if response.headers["content-type"].startswith("text/event-stream"):
        assert response.status_code == 200
        return final(events_of(response))
    return expect_json(response, 200, 0)["data"]


@pytest.mark.parametrize("path", ["/api/ai/chat", URL], ids=["chat", "stream"])
def test_attached_document_falls_back_to_ordered_visible_opening_chunks(
    client, sessions, llm, tokens, path
):
    with sessions.begin() as db:
        add_document(db, "attached", "FALLBACK-0")
        db.add_all(
            KbChunk(
                document_id="attached",
                club_id="c-1",
                visibility="manager" if index == 1 else "public",
                chunk_index=index,
                content=f"FALLBACK-{index}",
            )
            for index in reversed(range(1, 8))
        )

    attached = post(client, tokens["student"], "全文概览", path, documentId="attached")
    result = attachment_answer(attached)
    prompt = llm.calls[-1][-1]["content"]
    positions = [prompt.index(f"FALLBACK-{index}") for index in (0, 2, 3, 4, 5)]
    assert positions == sorted(positions)
    assert all(
        mark not in prompt for mark in ("FALLBACK-1", "FALLBACK-6", "FALLBACK-7", "OPEN-MARK")
    )
    assert [ref["docId"] for ref in result["references"]] == ["attached"]

    ordinary = post(client, tokens["student"], path=path, conversationId=result["conversationId"])
    assert [ref["docId"] for ref in attachment_answer(ordinary)["references"]] == ["open"]
    assert "OPEN-MARK" in llm.calls[-1][-1]["content"]
    assert counts(sessions) == (1, 4)


@pytest.mark.parametrize("path", ["/api/ai/chat", URL], ids=["chat", "stream"])
def test_attached_document_prefers_relevant_deep_chunks(client, sessions, llm, tokens, path):
    with sessions.begin() as db:
        add_document(db, "elsewhere", "赤道转台编码器校准标准 UNSELECTED-MARK")
        db.add(
            KbChunk(
                document_id="open",
                club_id="c-1",
                visibility="public",
                chunk_index=18,
                content="赤道转台编码器校准标准 DEEP-MARK",
            )
        )
    response = post(client, tokens["student"], "赤道转台编码器校准标准", path, documentId="open")
    assert [ref["docId"] for ref in attachment_answer(response)["references"]] == ["open"]
    prompt = llm.calls[-1][-1]["content"]
    assert "DEEP-MARK" in prompt
    assert "OPEN-MARK" not in prompt and "UNSELECTED-MARK" not in prompt


@pytest.mark.parametrize("path", ["/api/ai/chat", URL], ids=["chat", "stream"])
def test_attachment_scope_missing_deleted_and_empty_return_json_without_saving(
    client, sessions, llm, tokens, path
):
    with sessions.begin() as db:
        add_document(db, "removed", "已删除正文")
        add_document(db, "empty", "原本的正文")
        db.get(KbDocument, "removed").deleted_at = utcnow()
        db.execute(delete(KbChunk).where(KbChunk.document_id == "empty"))

    expected = {"code": 1404, "message": "文档不存在或不可查看", "data": None}
    for role, document_id, scope in (
        ("student", "missing", {}),
        ("student", "inner", {}),
        ("admin", "boss", {}),
        ("owner", "removed", {}),
        ("student", "open", {"clubId": "c-2"}),
    ):
        response = post(client, tokens[role], path=path, documentId=document_id, **scope)
        assert expect_json(response, 200, 1404) == expected

    response = post(client, tokens["student"], path=path, documentId="empty")
    assert expect_json(response, 200, 1003)["message"] == "这份文档没有可用于问答的文字"
    assert not llm.calls and counts(sessions) == (0, 0)


@pytest.mark.parametrize("path", ["/api/ai/chat", URL], ids=["chat", "stream"])
def test_attachment_rechecks_membership_and_inherits_conversation_scope(
    client, sessions, llm, tokens, path
):
    with sessions.begin() as db:
        db.add(Member(id="attached-member", club_id="c-1", user_id="u-student", role="member"))
        add_document(db, "open-b", "其他社团的公开资料", club_id="c-2")

    student = tokens["student"]
    initial = post(client, student, path=path, documentId="inner", clubId="c-1")
    conversation_id = attachment_answer(initial)["conversationId"]
    assert "MEMBER-MARK" in llm.calls[-1][-1]["content"]
    with sessions.begin() as db:
        db.delete(db.get(Member, "attached-member"))

    for document_id in ("inner", "open-b"):
        response = post(
            client, student, path=path, documentId=document_id, conversationId=conversation_id
        )
        assert expect_json(response, 200, 1404)["message"] == "文档不存在或不可查看"
    assert len(llm.calls) == 1 and counts(sessions) == (1, 2)
