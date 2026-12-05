"""知识库检索。

以后换成向量检索时，只需实现同样签名的 search（满足 Retriever），并同样用
permissions.chunk_filter 在查询条件里过滤权限，调用方无需改动。
"""

from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import Select, select
from sqlalchemy.dialects.mysql import match
from sqlalchemy.orm import Session

from app.models import KbChunk, KbDocument
from app.permissions import Scope, chunk_filter, document_filter

TOP_K = 5
SEARCH_LIMIT = 20
# 同一文档可能占据多个靠前片段，检索文档时多取一些再去重
SEARCH_CHUNKS = 100


@dataclass(frozen=True)
class Chunk:
    document_id: str
    club_id: str
    title: str
    content: str
    score: float


class Retriever(Protocol):
    def __call__(
        self,
        db: Session,
        user_scope: Scope,
        query: str,
        club_id: str | None = None,
        top_k: int = TOP_K,
    ) -> list[Chunk]: ...


def _allowed_chunks(score, user_scope: Scope, club_id: str | None) -> Select:
    """权限与软删除条件在 SQL 的 WHERE 中完成，无权内容不会读入应用。"""
    return (
        select(KbChunk.document_id, KbChunk.club_id, KbDocument.title, KbChunk.content, score)
        .join(KbDocument, KbDocument.id == KbChunk.document_id)
        .where(KbDocument.deleted_at.is_(None), chunk_filter(user_scope, club_id))
    )


def search(
    db: Session,
    user_scope: Scope,
    query: str,
    club_id: str | None = None,
    top_k: int = TOP_K,
    min_score: float = 0,
) -> list[Chunk]:
    """MySQL 全文检索（自然语言模式，ngram）；没有命中时退化为整句 LIKE。"""
    text = query.strip()
    if not text:
        return []
    relevance = match(KbChunk.content, against=text).in_natural_language_mode()
    rows = db.execute(
        _allowed_chunks(relevance.label("score"), user_scope, club_id)
        .where(relevance > min_score)
        .order_by(relevance.desc(), KbChunk.document_id, KbChunk.chunk_index)
        .limit(top_k)
    ).all()
    if not rows:
        rows = db.execute(
            _allowed_chunks(KbChunk.chunk_index, user_scope, club_id)
            .where(KbChunk.content.contains(text, autoescape=True))
            .order_by(KbDocument.created_at.desc(), KbChunk.document_id, KbChunk.chunk_index)
            .limit(top_k)
        ).all()
        return [Chunk(*row[:4], score=0.0) for row in rows]
    return [Chunk(*row[:4], score=float(row[4])) for row in rows]


def search_documents(
    db: Session,
    user_scope: Scope,
    keyword: str,
    club_id: str | None = None,
    min_score: float = 0,
    limit: int = SEARCH_LIMIT,
) -> list[KbDocument]:
    """按标题或内容找文档：标题匹配在前，其余按片段相关度排列。"""
    titled = db.scalars(
        select(KbDocument)
        .where(
            document_filter(user_scope, club_id),
            KbDocument.title.contains(keyword, autoescape=True),
        )
        .order_by(KbDocument.created_at.desc(), KbDocument.id)
        .limit(limit)
    ).all()
    found = {document.id: document for document in titled}
    hits = search(db, user_scope, keyword, club_id, SEARCH_CHUNKS, min_score)
    for hit in hits:
        if len(found) >= limit:
            break
        if hit.document_id not in found:
            found[hit.document_id] = db.get(KbDocument, hit.document_id)
    return list(found.values())
