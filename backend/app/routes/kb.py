"""社团知识库文档接口。上传与删除自行管理事务，解析文件时不占用数据库事务。"""

from typing import Annotated

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from sqlalchemy import delete, select

from app.common import fail, ok, page_result, utcnow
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


@router.post("/documents")
def upload_document(
    request: Request,
    file: Annotated[UploadFile | None, File()] = None,
    visibility: Annotated[str, Form()] = "",
    clubId: Annotated[str, Form(max_length=36)] = "",
):
    sessions = request.app.state.sessions
    with sessions.begin() as db:
        user = authenticate(request, db)
        club_id = target_club(user, clubId.strip())
        managed_club(db, user, club_id)

    if file is None:
        fail(1003, "请选择文件")
    if visibility not in LEVELS:
        fail(1003, "可见级别不合法")
    filename = sanitize_filename(file.filename)
    extension = extension_of(filename)
    data = file.file.read(MAX_BYTES + 1)
    check_size(data)
    pieces = split_text(extract_text(extension, data))

    with sessions.begin() as db:
        user = authenticate(request, db)
        managed_club(db, user, club_id, lock=True)  # 解析期间权限可能已变化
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


@router.delete("/documents/{document_id}")
def delete_document(document_id: str, request: Request):
    with request.app.state.sessions.begin() as db:
        user = authenticate(request, db)
        document = db.scalar(
            select(KbDocument)
            .where(KbDocument.id == document_id, KbDocument.deleted_at.is_(None))
            .with_for_update()
        )
        if document is None:
            fail(1404, "文档不存在")
        managed_club(db, user, document.club_id)
        document.deleted_at = utcnow()
        db.execute(delete(KbChunk).where(KbChunk.document_id == document.id))
    return ok()
