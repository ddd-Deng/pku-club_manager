"""直接写入知识库测试数据（假内容）。"""

from app.models import KbChunk, KbDocument, Member, User


def add_document(
    db, doc_id: str, content: str, club_id: str = "c-1", visibility: str = "public", title=None
) -> None:
    db.add(
        KbDocument(
            id=doc_id,
            club_id=club_id,
            title=title or f"{doc_id}.txt",
            filename=title or f"{doc_id}.txt",
            size=len(content.encode()),
            visibility=visibility,
            uploaded_by="u-admin",
        )
    )
    db.flush()
    db.add(
        KbChunk(
            document_id=doc_id,
            club_id=club_id,
            visibility=visibility,
            chunk_index=0,
            content=content,
        )
    )


def add_user(db, user_id: str, number: str, club_id: str | None = None, role: str = "") -> None:
    db.add(
        User(
            id=user_id,
            name=user_id,
            student_no=number,
            email=f"{user_id}@example.test",
            password_hash="not-a-real-hash",
        )
    )
    db.flush()
    if club_id:
        db.add(Member(club_id=club_id, user_id=user_id, role=role))
