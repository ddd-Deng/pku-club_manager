"""审计接入与审计查询接口。模型一律为假实现。"""

import logging
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import String, select, text

from app import audit
from app.models import AiAuditLog
from tests.conftest import headers
from tests.fake_llm import completion, mock_client
from tests.test_ai_api import app_client, ask, client, data, expect, library, llm, login, upload

__all__ = ["client", "library", "llm"]  # 复用的 fixture

pytestmark = pytest.mark.mysql


@pytest.fixture(autouse=True)
def knowledge_base_only(monkeypatch):
    """本文件验证审计中的知识库字段；平台数据的审计见 test_ai_platform.py。"""
    monkeypatch.setattr("app.routes.ai.collect", lambda *args, **kwargs: [])


MARKER = "XQZ特征字符串7713"
URL = "/api/admin/ai/audit-logs"


def rows(sessions) -> list[AiAuditLog]:
    with sessions() as db:
        return list(db.scalars(select(AiAuditLog)))


def dump_text_columns(sessions) -> str:
    columns = [
        column.name
        for column in AiAuditLog.__table__.columns
        if isinstance(column.type, String) or column.type.__class__.__name__ == "JSON"
    ]
    assert {"user_id", "model", "ref_doc_ids", "action"} <= set(columns)
    with sessions() as db:
        selected = ",".join(f"CAST({name} AS CHAR)" for name in columns)
        return str(db.execute(text(f"SELECT {selected} FROM ai_audit_logs")).all())


def test_successful_chat_writes_one_ok_row_with_visible_doc_ids(client, llm, tokens, library):
    result = data(ask(client, tokens["student"], "社团例会时间"))
    (row,) = rows(library)
    assert (row.action, row.status, row.user_id) == ("chat", "ok", "u-student")
    assert (row.ref_doc_ids, row.hit_count, row.question_length) == (["open"], 1, 6)
    assert (row.model, row.prompt_tokens, row.completion_tokens) == ("fake-model", 11, 7)
    assert row.conversation_id == result["conversationId"] and row.error_code is None


def test_no_hit_writes_no_hit_without_model(client, llm, tokens, library):
    data(ask(client, tokens["student"], "火星基地气象"))
    (row,) = rows(library)
    assert (row.status, row.model, row.hit_count, row.ref_doc_ids) == ("no_hit", None, 0, [])
    assert llm.calls == []


def test_denied_upload_and_delete_write_denied(client, tokens, library):
    expect(upload(client, tokens["owner"], clubId="c-2"), 403, 403)
    expect(client.delete("/api/kb/documents/far", headers=headers(tokens["owner"])), 403, 403)
    expect(upload(client, tokens["student"], clubId=MARKER[:3] + "-not-a-club"), 403, 403)
    found = {(r.action, r.status, r.club_id, r.user_id) for r in rows(library)}
    assert found == {
        ("kb_upload", "denied", "c-2", "u-club"),
        ("kb_delete", "denied", "c-2", "u-club"),
        ("kb_upload", "denied", None, "u-student"),
    }
    assert all(r.ref_doc_ids == [] for r in rows(library))


def test_upload_delete_search_and_conversation_delete_are_recorded(client, tokens, library):
    owner = headers(tokens["owner"])
    created = data(upload(client, tokens["owner"], "器材借用".encode()))["id"]
    data(client.get("/api/ai/documents/search?keyword=器材借用&clubId=c-1", headers=owner))
    data(client.get("/api/ai/documents/search?keyword=火星基地", headers=owner))
    data(client.delete(f"/api/kb/documents/{created}", headers=owner))
    conversation = data(ask(client, tokens["owner"]))["conversationId"]
    data(client.delete(f"/api/ai/conversations/{conversation}", headers=owner))
    found = {(r.action, r.status): r for r in rows(library)}
    assert set(found) == {
        ("kb_upload", "ok"),
        ("search", "ok"),
        ("search", "no_hit"),
        ("kb_delete", "ok"),
        ("chat", "ok"),
        ("conversation_delete", "ok"),
    }
    assert found["kb_upload", "ok"].ref_doc_ids == [created]
    assert found["search", "ok"].ref_doc_ids == [created]
    assert (found["search", "ok"].club_id, found["search", "ok"].question_length) == ("c-1", 4)
    assert found["conversation_delete", "ok"].conversation_id == conversation


def test_llm_failure_writes_error_5000(client, llm, tokens, library):
    llm.error = True
    expect(ask(client, tokens["student"]), 503, 5000)
    (row,) = rows(library)
    assert (row.status, row.error_code, row.model) == ("error", 5000, "fake-model")
    assert row.ref_doc_ids == ["open"] and row.prompt_tokens is None


def test_missing_api_key_writes_error_without_model(sessions, library):
    with app_client(sessions, None) as plain:
        expect(ask(plain, login(plain, "2024001")), 503, 5000)
    (row,) = rows(sessions)
    assert (row.status, row.error_code, row.model, row.hit_count) == ("error", 5000, None, 0)


def test_audit_never_contains_question_answer_reasoning_or_material(sessions, library, caplog):
    replies = iter([completion("回答-ANSWER-MARK", reasoning="思考-REASON-MARK"), completion("")])
    real, _ = mock_client(lambda r: next(replies))
    with app_client(sessions, real) as test_client, caplog.at_level(logging.DEBUG):
        token = login(test_client, "2024001")
        data(ask(test_client, token, f"社团例会 {MARKER}"))
        expect(ask(test_client, token, f"社团例会 {MARKER}"), 503, 5000)
        data(ask(test_client, token, MARKER, clubId="c-3"))
        data(test_client.get(f"/api/ai/documents/search?keyword={MARKER}", headers=headers(token)))
    assert len(rows(sessions)) == 4
    stored = dump_text_columns(sessions)
    for secret in (MARKER, "ANSWER-MARK", "REASON-MARK", "OPEN-MARK", "fake-key-for-test"):
        assert secret not in stored
    # 应用日志（不含测试客户端自身记录的请求地址）
    own = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("app."))
    for secret in (MARKER, "ANSWER-MARK", "REASON-MARK", "OPEN-MARK", "fake-key-for-test"):
        assert secret not in own


def test_audit_failure_does_not_break_requests(client, tokens, library, monkeypatch, caplog):
    def broken(**fields):
        raise RuntimeError("特征异常详情")

    monkeypatch.setattr(audit, "AiAuditLog", broken)
    with caplog.at_level(logging.ERROR, logger="app.audit"):
        assert data(ask(client, tokens["student"]))["answer"]
        data(upload(client, tokens["owner"]))
        expect(upload(client, tokens["student"]), 403, 403)
    assert "审计写入失败：RuntimeError" in caplog.text and "特征异常详情" not in caplog.text


@pytest.mark.parametrize("role", ["student", "owner"])
def test_audit_endpoint_is_admin_only(client, tokens, role):
    expect(client.get(URL, headers=headers(tokens[role])), 403, 403)
    expect(client.get(URL), 401, 401)


def test_audit_endpoint_filters_and_paging(client, tokens, library):
    data(ask(client, tokens["student"], clubId="c-1"))
    data(ask(client, tokens["student"], "火星基地气象"))
    data(ask(client, tokens["owner"]))
    expect(upload(client, tokens["owner"], clubId="c-2"), 403, 403)

    def logs(**params):
        return data(client.get(URL, params=params, headers=headers(tokens["admin"])))

    first = logs(pageSize=3)
    assert (first["total"], len(first["list"]), first["page"]) == (4, 3, 1)
    assert len(logs(pageSize=3, page=2)["list"]) == 1
    assert logs(userId="u-student")["total"] == 2
    assert logs(clubId="c-1")["total"] == 1
    assert logs(action="kb_upload")["total"] == 1
    assert logs(status="no_hit", userId="u-student")["total"] == 1
    now = datetime.now(UTC)
    hour = timedelta(hours=1)
    assert logs(**{"from": (now - hour).isoformat(), "to": (now + hour).isoformat()})["total"] == 4
    assert logs(**{"from": (now + hour).isoformat()})["total"] == 0
    assert logs(to=(now - hour).isoformat())["total"] == 0
    assert set(first["list"][0]) == {
        "id",
        "userId",
        "clubId",
        "conversationId",
        "action",
        "status",
        "errorCode",
        "hitCount",
        "refDocIds",
        "questionLength",
        "model",
        "latencyMs",
        "promptTokens",
        "completionTokens",
        "createdAt",
    }
    for query in ("action=drop", "status=x", "from=yesterday", "from=2026-01-01T00:00:00"):
        expect(client.get(f"{URL}?{query}", headers=headers(tokens["admin"])), 200, 1003)


def test_audit_records_cannot_be_changed(client, tokens):
    for method in ("post", "put", "delete"):
        response = getattr(client, method)(URL, headers=headers(tokens["admin"]))
        assert response.status_code == 405
