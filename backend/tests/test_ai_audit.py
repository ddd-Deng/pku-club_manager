"""审计写入函数测试。"""

import logging
from contextlib import contextmanager

import pytest
from sqlalchemy import select

from app import audit
from app.models import AiAuditLog


class CapturingSessions:
    def __init__(self, error: Exception | None = None):
        self.added, self.error = [], error

    @contextmanager
    def begin(self):
        if self.error:
            raise self.error
        yield self

    def add(self, item):
        self.added.append(item)


def test_only_id_like_values_are_stored():
    sessions = CapturingSessions()
    audit.record(
        sessions,
        user_id="u-1",
        action="search",
        status="denied",
        club_id="这是一段不应写入的文字",
        conversation_id="x" * 37,
        ref_doc_ids=["kb-1", "两个 单词", ""],
    )
    (row,) = sessions.added
    assert (row.club_id, row.conversation_id, row.ref_doc_ids) == (None, None, ["kb-1"])


def test_write_failure_is_swallowed_and_logs_type_only(caplog):
    secret = "特征内容-do-not-log"
    with caplog.at_level(logging.ERROR, logger="app.audit"):
        audit.record(
            CapturingSessions(RuntimeError(secret)), user_id="u-1", action="chat", status="ok"
        )
    assert "审计写入失败" in caplog.text and "RuntimeError" in caplog.text
    assert secret not in caplog.text


@pytest.mark.mysql
def test_record_commits_independently_of_a_rolled_back_request(sessions):
    with pytest.raises(RuntimeError), sessions.begin():
        audit.record(
            sessions,
            user_id="u-student",
            action="kb_upload",
            status="denied",
            club_id="c-2",
        )
        raise RuntimeError("业务事务回滚")
    with sessions() as db:
        (row,) = db.scalars(select(AiAuditLog)).all()
    assert (row.status, row.club_id, row.ref_doc_ids) == ("denied", "c-2", [])


@pytest.mark.mysql
def test_invalid_enum_is_rejected_by_database_without_raising(sessions, caplog):
    with caplog.at_level(logging.ERROR, logger="app.audit"):
        audit.record(sessions, user_id="u-student", action="chat", status="bogus")
    with sessions() as db:
        assert db.scalars(select(AiAuditLog)).all() == []
    assert "审计写入失败" in caplog.text
