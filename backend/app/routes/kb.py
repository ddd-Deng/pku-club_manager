"""社团知识库文档接口。上传与删除自行管理事务，解析文件时不占用数据库事务。"""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from sqlalchemy import delete, select, update

from app import audit
from app.common import BusinessError, fail, ok, page_result, utcnow
from app.documents import (
    MAX_BYTES,
    check_size,
    extension_of,
    extract_text,
    sanitize_filename,
    split_text,
)
from app.models import KbChunk, KbDocument, User
from app.permissions import LEVELS, allowed_scope, document_list_filter, require_club
from app.security import CurrentUser, Db, authenticate, managed_club
from app.serializers import kb_document_data

router = APIRouter(prefix="/api/kb", tags=["社团知识库"])


def target_club(user: User, requested: str) -> str:
    """clubAdmin 省略时取本人社团；admin 必须指定。传了别的社团由 managed_club 拒绝。"""
    if requested:
        return requested
    if user.role == "clubAdmin":
        return user.club_id or ""
    if user.role == "admin":
        fail(1003, "请指定归属社团")
    return ""


@contextmanager
def audited_denial(sessions, action: audit.Action, who: dict) -> Iterator[None]:
    """管理权限被拒绝（403）时记录 denied；who 由调用块填入 user_id 与 club_id。"""
    try:
        yield
    except BusinessError as error:
        if error.code == 403 and "user_id" in who:
            audit.record(
                sessions,
                user_id=who["user_id"],
                action=action,
                status="denied",
                club_id=audit.existing_club_id(sessions, who.get("club_id")),
            )
        raise


@router.post("/documents")
def upload_document(
    request: Request,
    file: Annotated[UploadFile | None, File()] = None,
    visibility: Annotated[str, Form()] = "",
    clubId: Annotated[str, Form(max_length=36)] = "",
    replaceId: Annotated[str, Form(max_length=36)] = "",
):
    sessions, started, who = request.app.state.sessions, time.monotonic(), {}
    with audited_denial(sessions, "kb_upload", who), sessions.begin() as db:
        user = authenticate(request, db)
        who.update(user_id=user.id, club_id=clubId.strip() or user.club_id)
        club_id = target_club(user, clubId.strip())
        managed_club(db, user, club_id)

    if file is None:
        fail(1003, "请选择文件")
    if not replaceId and visibility not in LEVELS:
        fail(1003, "可见级别不合法")
    filename = sanitize_filename(file.filename)
    extension = extension_of(filename)
    data = file.file.read(MAX_BYTES + 1)
    check_size(data)
    settings = request.app.state.settings
    text = extract_text(extension, data, settings.kb_pdf_max_pages, settings.kb_pdf_timeout_seconds)
    pieces = split_text(text)

    with audited_denial(sessions, "kb_upload", who), sessions.begin() as db:
        user = authenticate(request, db)
        who.update(club_id=club_id)
        managed_club(db, user, club_id, lock=True)  # 解析期间权限可能已变化
        if replaceId:
            old = active_document(db, replaceId)
            if old.club_id != club_id:
                fail(1404, "文档不存在")
            visibility = old.visibility
            old.deleted_at = utcnow()
            db.execute(delete(KbChunk).where(KbChunk.document_id == old.id))
        document = KbDocument(
            club_id=club_id,
            title=filename,
            filename=filename,
            size=len(data),
            visibility=visibility,
            uploaded_by=user.id,
        )
        db.add(document)
        db.flush()
        db.add_all(
            KbChunk(
                document_id=document.id,
                club_id=club_id,
                visibility=visibility,
                chunk_index=index,
                content=piece,
            )
            for index, piece in enumerate(pieces)
        )
        db.flush()
        result = kb_document_data(db, document)
    # 业务事务提交成功后才记 ok
    audit.record(
        sessions,
        user_id=who["user_id"],
        action="kb_upload",
        status="ok",
        club_id=club_id,
        ref_doc_ids=[result["id"]],
        latency_ms=audit.elapsed_ms(started),
    )
    return ok(result)


@router.get("/documents")
def list_documents(
    db: Db,
    user: CurrentUser,
    clubId: str = Query("", max_length=36),
    page: int = Query(1, ge=1),
    pageSize: int = Query(10, ge=1, le=100),
):
    if clubId:
        require_club(db, clubId)
    clause = document_list_filter(user, allowed_scope(db, user), clubId or None)
    query = select(KbDocument).where(clause).order_by(KbDocument.created_at.desc(), KbDocument.id)
    return ok(page_result(db, query, page, pageSize, lambda item: kb_document_data(db, item)))


def active_document(db, document_id):
    item = db.scalar(
        select(KbDocument)
        .where(KbDocument.id == document_id, KbDocument.deleted_at.is_(None))
        .with_for_update()
    )
    if item is None:
        fail(1404, "文档不存在")
    return item


@router.put("/documents/{document_id}/visibility")
def change_visibility(document_id: str, request: Request, visibility: Annotated[str, Form()]):
    if visibility not in LEVELS:
        fail(1003, "可见级别不合法")
    sessions, who = request.app.state.sessions, {}
    with audited_denial(sessions, "kb_upload", who), sessions.begin() as db:
        user = authenticate(request, db)
        item = active_document(db, document_id)
        who.update(user_id=user.id, club_id=item.club_id)
        managed_club(db, user, item.club_id)
        item.visibility = visibility
        db.execute(
            update(KbChunk).where(KbChunk.document_id == item.id).values(visibility=visibility)
        )
        result = kb_document_data(db, item)
    audit.record(sessions, **who, action="kb_upload", status="ok", ref_doc_ids=[document_id])
    return ok(result)


@router.delete("/documents/{document_id}")
def delete_document(document_id: str, request: Request):
    sessions, started, who = request.app.state.sessions, time.monotonic(), {}
    with audited_denial(sessions, "kb_delete", who), sessions.begin() as db:
        user = authenticate(request, db)
        who.update(user_id=user.id)
        document = active_document(db, document_id)
        who.update(club_id=document.club_id)
        managed_club(db, user, document.club_id)
        document.deleted_at = utcnow()
        db.execute(delete(KbChunk).where(KbChunk.document_id == document.id))
    audit.record(
        sessions,
        user_id=who["user_id"],
        action="kb_delete",
        status="ok",
        club_id=who["club_id"],
        ref_doc_ids=[document_id],
        latency_ms=audit.elapsed_ms(started),
    )
    return ok()
