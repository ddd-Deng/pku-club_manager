"""知识库检索。

以后换成向量检索时，只需实现同样签名的 search（满足 Retriever），并同样用
permissions.chunk_filter 在查询条件里过滤权限，调用方无需改动。
"""

import re
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import Select, and_, literal, select
from sqlalchemy.dialects.mysql import match
from sqlalchemy.orm import Session

from app.common import fail
from app.models import KbChunk, KbDocument
from app.permissions import Scope, chunk_filter, document_filter

TOP_K = 3

# ---- 标题检索 ----------------------------------------------------------
# 问题里只出现文件标题（如“招新说明里写了什么”）时，正文检索搜不到，需要按标题找文档。
# 设计：
# 1. 权限先于匹配：先用 document_filter（SQL 层：未删除 + 可见级别 + clubId 只缩小）取出用户
#    可访问文档的标题，再在这些标题里匹配；无权访问的文档标题不参与匹配，也不影响结果。
# 2. 核心词：去掉扩展名、开头“编号+分隔符”（如 02_）；文件名里的可见级别词和泛词都当作分隔符
#    拆开（“招新说明汇总表”去掉“说明”得到“招新”“汇总表”），再按中文连续段／英数字连续段取词
#    （版本号之类的后缀因此不影响匹配）。命中规则（任一核心词满足即命中该文档）：
#    A. 核心词长度 ≥2、不是纯数字，且完整出现在问题里；
#    B. 核心词与问题有 ≥3 个字符的公共子串（纯数字不算）。
#    泛词本身永远不是核心词，所以“社团”不会命中“社团章程”，泛词也不会命中任何文档。
# 3. 命中文档按（规则 A 优先、词段越长越前；规则 B 按公共 3 字片段数；同分新文档在前）排序，
#    至多取 TITLE_DOCS 个文档、每个文档开头 TITLE_CHUNKS_PER_DOC 个片段，总数不超过 TOP_K-1
#    （至少留一个位置给全文结果），最佳命中的文档优先。
# 4. 标题命中的片段相关度记为 TITLE_SCORE：它不来自全文检索，不与全文相关度比较，也不受
#    KB_MIN_SCORE 限制，固定排在全文结果前面。
TITLE_DOCS = 2
TITLE_CHUNKS_PER_DOC = 2
TITLE_SCAN_LIMIT = 1000  # 参与标题匹配的文档数上限（按新到旧）
TITLE_SCORE = 1_000_000.0
MIN_TITLE_CHARS = 2
MIN_COMMON_CHARS = 3
# 泛词：任何社团的资料标题里都可能出现，不能作为命中依据；标题里它们只起分隔作用
GENERIC_WORDS = (
    "社团",
    "资料",
    "说明",
    "通知",
    "文档",
    "文件",
    "内容",
    "信息",
    "公告",
    "介绍",
    "简介",
)
# 文件名里表示可见级别的词，与标题内容无关
LEVEL_WORDS = ("公开", "会员", "成员", "骨干", "管理者")
_EXTENSION = re.compile(r"\.[A-Za-z0-9]{1,5}$")
_NUMBER_PREFIX = re.compile(r"^\s*\d+[\s_\-.、)）]+")
_TOKEN = re.compile(r"[\u4e00-\u9fff]+|[A-Za-z0-9]+")  # 中文连续段或英数字连续段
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
    chunk_index: int | None = None


class Retriever(Protocol):
    def __call__(
        self,
        db: Session,
        user_scope: Scope,
        query: str,
        club_id: str | None = None,
        top_k: int = TOP_K,
    ) -> list[Chunk]: ...


def title_terms(title: str) -> list[str]:
    """文件标题的核心词：去掉扩展名和编号前缀，可见级别词与泛词当分隔符，再取连续段。"""
    name = _NUMBER_PREFIX.sub("", _EXTENSION.sub("", title.strip()))
    for word in (*LEVEL_WORDS, *GENERIC_WORDS):
        name = name.replace(word, " ")
    return [term for term in _TOKEN.findall(name) if len(term) >= MIN_TITLE_CHARS]


def title_match(title: str, question: str) -> tuple[int, int] | None:
    """标题与问题的匹配强度，越大越相关；没有命中返回 None。

    规则 A（核心词完整出现）排在规则 B（公共 3 字片段）之前。
    """
    text = question.casefold()
    best_a, grams = 0, set()
    for term in (term.casefold() for term in title_terms(title)):
        if not term.isdigit() and term in text:
            best_a = max(best_a, len(term))
        for start in range(len(term) - MIN_COMMON_CHARS + 1):
            gram = term[start : start + MIN_COMMON_CHARS]
            if not gram.isdigit() and gram in text:
                grams.add(gram)
    if best_a:
        return 2, best_a
    return (1, len(grams)) if grams else None


def title_chunks(
    db: Session,
    user_scope: Scope,
    query: str,
    club_id: str | None = None,
    limit: int = TITLE_DOCS * TITLE_CHUNKS_PER_DOC,
) -> list[Chunk]:
    """标题命中文档的开头片段，至多 limit 个。权限在 SQL 层先过滤，无权访问的标题不参与匹配。

    最佳命中的文档优先，取它开头的 TITLE_CHUNKS_PER_DOC 个片段；名额有剩余才取下一个文档。
    """
    if limit <= 0:
        return []
    visible = db.execute(
        select(KbDocument.id, KbDocument.title)
        .where(document_filter(user_scope, club_id))
        .order_by(KbDocument.created_at.desc(), KbDocument.id)
        .limit(TITLE_SCAN_LIMIT)
    ).all()
    ranked = []
    for position, (document_id, title) in enumerate(visible):
        strength = title_match(title, query)
        if strength:
            ranked.append((strength, -position, document_id))
    ranked.sort(reverse=True)
    chunks: list[Chunk] = []
    for _, _, document_id in ranked[:TITLE_DOCS]:
        room = min(TITLE_CHUNKS_PER_DOC, limit - len(chunks))
        if room <= 0:
            break
        rows = db.execute(
            _allowed_chunks(literal(TITLE_SCORE).label("score"), user_scope, club_id)
            .where(KbChunk.document_id == document_id)
            .order_by(KbChunk.chunk_index)
            .limit(room)
        ).all()
        chunks += [Chunk(*row[:4], score=float(row[4]), chunk_index=row[5]) for row in rows]
    return chunks


def _allowed_chunks(
    score, user_scope: Scope, club_id: str | None, document_id: str | None = None
) -> Select:
    """权限与软删除条件在 SQL 的 WHERE 中完成，无权内容不会读入应用。"""
    query = (
        select(
            KbChunk.document_id,
            KbChunk.club_id,
            KbDocument.title,
            KbChunk.content,
            score,
            KbChunk.chunk_index,
        )
        .join(KbDocument, KbDocument.id == KbChunk.document_id)
        .where(chunk_filter(user_scope, club_id))
    )
    if document_id is None:
        return query.where(KbDocument.deleted_at.is_(None))
    return query.where(KbDocument.id == document_id, document_filter(user_scope, club_id))


def search(
    db: Session,
    user_scope: Scope,
    query: str,
    club_id: str | None = None,
    top_k: int = TOP_K,
    min_score: float = 0,
    *,
    document_id: str | None = None,
) -> list[Chunk]:
    """MySQL 全文检索（自然语言模式，ngram）；没有命中时退化为整句 LIKE。"""
    text = query.strip()
    if not text:
        return []
    relevance = match(KbChunk.content, against=text).in_natural_language_mode()
    rows = db.execute(
        _allowed_chunks(relevance.label("score"), user_scope, club_id, document_id)
        .where(relevance > min_score)
        .order_by(relevance.desc(), KbChunk.document_id, KbChunk.chunk_index)
        .limit(top_k)
    ).all()
    if not rows:
        rows = db.execute(
            _allowed_chunks(KbChunk.chunk_index, user_scope, club_id, document_id)
            .where(KbChunk.content.contains(text, autoescape=True))
            .order_by(KbDocument.created_at.desc(), KbChunk.document_id, KbChunk.chunk_index)
            .limit(top_k)
        ).all()
        return [Chunk(*row[:4], score=0.0, chunk_index=row[5]) for row in rows]
    return [Chunk(*row[:4], score=float(row[4]), chunk_index=row[5]) for row in rows]


def retrieve_document(
    db: Session,
    user_scope: Scope,
    question: str,
    document_id: str,
    club_id: str | None,
    top_k: int,
    min_score: float,
) -> list[Chunk]:
    """以指定文档回答，按正文相关度取片段，无命中时读取开头。"""
    ranked = search(db, user_scope, question, club_id, top_k, min_score, document_id=document_id)
    if ranked:
        return ranked
    rows = db.execute(
        select(
            KbDocument.id, KbChunk.club_id, KbDocument.title, KbChunk.content, KbChunk.chunk_index
        )
        .select_from(KbDocument)
        .outerjoin(
            KbChunk, and_(KbChunk.document_id == KbDocument.id, chunk_filter(user_scope, club_id))
        )
        .where(KbDocument.id == document_id, document_filter(user_scope, club_id))
        .order_by(KbChunk.chunk_index)
        .limit(top_k)
    ).all()
    if not rows:
        fail(1404, "文档不存在或不可查看")
    if rows[0].content is None:
        fail(1003, "这份文档没有可用于问答的文字")
    return [Chunk(*row[:4], score=0.0, chunk_index=row[4]) for row in rows]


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


def retrieve(
    db: Session,
    user_scope: Scope,
    query: str,
    club_id: str | None = None,
    top_k: int = TOP_K,
    min_score: float = 0,
) -> list[Chunk]:
    """问答使用的检索：标题命中的片段在前，其后是全文检索结果；去重后总数不超过 top_k。

    标题命中的片段至多 top_k-1 个，保证至少有一个位置留给全文结果（top_k 为 1 时不取标题片段）。
    """
    merged: list[Chunk] = []
    seen: set[tuple[str, str]] = set()
    found = search(db, user_scope, query, club_id, top_k, min_score)
    for chunk in [*title_chunks(db, user_scope, query, club_id, top_k - 1), *found]:
        key = (chunk.document_id, chunk.content)
        if key not in seen:
            seen.add(key)
            merged.append(chunk)
    return merged[:top_k]
