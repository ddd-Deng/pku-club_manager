"""Preview uploaded text using the same visibility rules as AI retrieval."""

import pytest
from sqlalchemy import delete

from app.common import utcnow
from app.models import KbChunk, KbDocument, Member
from tests.conftest import headers
from tests.kb_data import add_document

pytestmark = pytest.mark.mysql

MISSING = {"code": 1404, "message": "文档不存在", "data": None}


def preview(client, token, document_id):
    return client.get(f"/api/ai/documents/{document_id}/content", headers=headers(token))


def assert_missing(response):
    assert response.status_code == 200
    assert response.json() == MISSING


def test_preview_uses_document_visibility_and_current_membership(client, sessions, tokens):
    with sessions.begin() as db:
        for level in ("public", "member", "officer", "manager"):
            add_document(db, f"preview-{level}", f"正文 {level}", visibility=level)
        add_document(db, "other-manager", "另一个社团的资料", club_id="c-2", visibility="manager")

    student, owner, admin = (tokens[role] for role in ("student", "owner", "admin"))
    for token in (student, admin):
        assert preview(client, token, "preview-public").json()["data"] == {"content": "正文 public"}
        for level in ("member", "officer", "manager"):
            assert_missing(preview(client, token, f"preview-{level}"))

    for level in ("public", "member", "officer", "manager"):
        assert preview(client, owner, f"preview-{level}").json()["data"] == {
            "content": f"正文 {level}"
        }
    assert_missing(preview(client, owner, "other-manager"))

    with sessions.begin() as db:
        db.add(Member(id="m-preview", club_id="c-1", user_id="u-student", role="member"))
    assert preview(client, student, "preview-member").json()["data"] == {"content": "正文 member"}
    assert_missing(preview(client, student, "preview-officer"))

    with sessions.begin() as db:
        db.delete(db.get(Member, "m-preview"))
    assert_missing(preview(client, student, "preview-member"))


def test_preview_filters_chunks_and_missing_and_deleted_documents(client, sessions, tokens):
    with sessions.begin() as db:
        add_document(db, "preview-public", "公开资料")
        add_document(db, "preview-manager", "管理资料", visibility="manager")
        add_document(db, "preview-deleted", "已删除资料")
        add_document(db, "preview-empty", "曾经的资料")
        db.get(KbDocument, "preview-deleted").deleted_at = utcnow()
        db.execute(delete(KbChunk).where(KbChunk.document_id == "preview-empty"))
        db.add_all(
            [
                KbChunk(
                    document_id="preview-public",
                    club_id="c-1",
                    visibility="manager",
                    chunk_index=1,
                    content="受限残留片段",
                ),
                KbChunk(
                    document_id="preview-manager",
                    club_id="c-1",
                    visibility="public",
                    chunk_index=1,
                    content="公开残留片段",
                ),
            ]
        )

    student = tokens["student"]
    assert preview(client, student, "preview-public").json()["data"] == {"content": "公开资料"}
    empty = preview(client, student, "preview-empty")
    assert empty.json() == {"code": 0, "message": "ok", "data": {"content": ""}}
    assert empty.headers["Cache-Control"] == "private, no-store"
    for document_id in ("missing", "preview-manager", "preview-deleted"):
        assert_missing(preview(client, student, document_id))
    assert_missing(preview(client, tokens["owner"], "preview-deleted"))


def test_preview_restores_uploaded_text_and_disables_caching(client, tokens):
    text = "周会安排\n" + "甲" * 480 + "乙" * 470 + "\n第二部分" + "丙" * 200
    uploaded = client.post(
        "/api/kb/documents",
        headers=headers(tokens["owner"]),
        files={"file": ("preview.txt", text.encode(), "text/plain")},
        data={"visibility": "public"},
    )
    assert uploaded.status_code == 200 and uploaded.json()["code"] == 0
    response = preview(client, tokens["student"], uploaded.json()["data"]["id"])
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.json() == {"code": 0, "message": "ok", "data": {"content": text}}
