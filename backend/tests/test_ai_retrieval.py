"""全文检索：权限过滤、软删除、退化匹配。"""

import pytest
from sqlalchemy import select

from app.common import utcnow
from app.models import KbChunk, KbDocument, User
from app.permissions import Scope, allowed_scope
from app.retrieval import search, search_documents
from tests.kb_data import add_document, add_user

pytestmark = pytest.mark.mysql


@pytest.fixture
def library(sessions):
    with sessions.begin() as db:
        add_user(db, "u-member", "9000001", "c-1", "member")
        add_document(db, "open", "社团例会每周三晚上举行", title="例会通知.txt")
        add_document(db, "inner", "社团例会的器材清单仅成员可见", visibility="member")
        add_document(db, "secret", "社团例会预算仅社长可见", visibility="manager")
        add_document(db, "other", "社团例会安排在周五", club_id="c-2", visibility="member")
    return sessions


def hits(sessions, user_id, query, club_id=None, **options) -> set[str]:
    with sessions() as db:
        scope = allowed_scope(db, db.get(User, user_id))
        return {chunk.document_id for chunk in search(db, scope, query, club_id, **options)}


@pytest.mark.parametrize(
    ("user_id", "expected"),
    [
        ("u-student", {"open"}),
        ("u-admin", {"open"}),
        ("u-member", {"open", "inner"}),
        ("u-club", {"open", "inner", "secret"}),
    ],
)
def test_search_returns_only_visible_chunks(library, user_id, expected):
    assert hits(library, user_id, "社团例会时间") == expected


def test_club_id_narrows_search(library):
    assert hits(library, "u-club", "社团例会", "c-2") == set()
    assert hits(library, "u-club", "社团例会", "c-1") == {"open", "inner", "secret"}


def test_search_excludes_soft_deleted_document_even_if_chunks_remain(library):
    with library.begin() as db:
        db.get(KbDocument, "open").deleted_at = utcnow()
    with library() as db:
        assert db.scalar(select(KbChunk.id).where(KbChunk.document_id == "open"))
        assert search(db, Scope(), "社团例会") == []
        assert search(db, Scope(), "社团例会每周三晚上举行") == []  # LIKE 退化路径
        assert search_documents(db, Scope(), "例会通知") == []  # 标题匹配


def test_top_k_and_chunk_fields(library):
    with library() as db:
        (chunk,) = search(db, Scope({"c-1": 4}), "社团例会", top_k=1)
    assert chunk.club_id == "c-1" and chunk.title and chunk.content and chunk.score > 0


def test_like_fallback_when_fulltext_finds_nothing(library):
    # 单个汉字短于 ngram 长度，全文检索无结果
    assert hits(library, "u-student", "晚") == {"open"}


def test_like_wildcards_are_literal(library):
    assert hits(library, "u-club", "%") == set()
    assert hits(library, "u-club", "_") == set()


def test_min_score_filters_fulltext_hits(library):
    assert hits(library, "u-student", "社团例会时间", min_score=10_000) == set()


def test_unrelated_or_blank_query_has_no_hit(library):
    assert hits(library, "u-club", "火星基地气象") == set()
    assert hits(library, "u-club", "   ") == set()


def test_document_search_matches_title_first_then_content(library):
    with library.begin() as db:
        add_document(db, "titled", "无关内容", title="周三.txt")
    with library() as db:
        found = [item.id for item in search_documents(db, Scope(), "周三")]
    assert found == ["titled", "open"]
    with library() as db:
        assert search_documents(db, Scope(), "inner") == []  # 无权文档的标题也不可见
