"""The AI document list pages metadata within the caller's retrieval scope."""

from datetime import datetime

import pytest
from sqlalchemy import delete

from app.common import utcnow
from app.models import KbChunk, KbDocument, Member
from tests.conftest import headers
from tests.kb_data import add_document

pytestmark = pytest.mark.mysql


def browse(client, token, **params):
    return client.get("/api/ai/documents", headers=headers(token), params=params)


def metadata_page(response):
    assert response.status_code == 200
    result = response.json()
    assert result["code"] == 0
    return result["data"]


def ids(data):
    return [document["id"] for document in data["list"]]


def test_browse_filters_by_current_visibility_club_and_deletion(client, sessions, tokens):
    with sessions.begin() as db:
        for level in ("public", "member", "officer", "manager"):
            add_document(db, f"{level}-a", "假资料正文", visibility=level)
        add_document(db, "public-b", "假资料正文", club_id="c-2")
        add_document(db, "manager-b", "假资料正文", club_id="c-2", visibility="manager")
        add_document(db, "deleted-a", "已删除正文")
        db.get(KbDocument, "deleted-a").deleted_at = utcnow()
        db.execute(delete(KbChunk).where(KbChunk.document_id == "public-a"))

    student, owner, admin = (tokens[role] for role in ("student", "owner", "admin"))
    for token in (student, admin):
        result = metadata_page(browse(client, token))
        assert set(ids(result)) == {"public-a", "public-b"}
        assert result["total"] == 2
        assert ids(metadata_page(browse(client, token, clubId="c-1"))) == ["public-a"]
        assert ids(metadata_page(browse(client, token, clubId="c-2"))) == ["public-b"]

    own_list = metadata_page(browse(client, owner, clubId="c-1"))
    assert set(ids(own_list)) == {"public-a", "member-a", "officer-a", "manager-a"}
    assert own_list["total"] == 4
    assert ids(metadata_page(browse(client, owner, clubId="c-2"))) == ["public-b"]
    assert metadata_page(browse(client, owner, clubId="c-3"))["list"] == []

    with sessions.begin() as db:
        db.add(Member(club_id="c-1", user_id="u-student", role="member"))
    member_list = metadata_page(browse(client, student, clubId="c-1"))
    assert set(ids(member_list)) == {"public-a", "member-a"}

    missing = browse(client, student, clubId="missing")
    assert missing.status_code == 200
    assert missing.json() == {"code": 1404, "message": "社团不存在", "data": None}


def test_browse_paginates_metadata_in_stable_order_without_caching(client, sessions, tokens):
    with sessions.begin() as db:
        for doc_id, day in (("old", 1), ("tie-b", 2), ("new", 3), ("tie-a", 2)):
            add_document(db, doc_id, "假资料正文")
            db.get(KbDocument, doc_id).created_at = datetime(2026, 1, day)

    student = tokens["student"]
    response = browse(client, student)
    assert response.headers["Cache-Control"] == "private, no-store"
    default = metadata_page(response)
    assert (default["page"], default["pageSize"], default["total"]) == (1, 10, 4)
    assert ids(default) == ["new", "tie-a", "tie-b", "old"]
    expected_fields = {"id", "clubId", "clubName", "title", "size", "visibility", "uploadedBy"}
    assert set(default["list"][0]) == expected_fields | {"uploadedAt"}

    for page, expected in ((1, ["new", "tie-a"]), (2, ["tie-b", "old"]), (3, [])):
        result = metadata_page(browse(client, student, page=page, pageSize=2))
        assert (result["page"], result["pageSize"], result["total"]) == (page, 2, 4)
        assert ids(result) == expected
    assert metadata_page(browse(client, student, pageSize=100))["pageSize"] == 100
    for params in ({"page": 0}, {"pageSize": 0}, {"pageSize": 101}):
        invalid = browse(client, student, **params)
        assert invalid.status_code == 200
        assert invalid.json()["code"] == 1003
