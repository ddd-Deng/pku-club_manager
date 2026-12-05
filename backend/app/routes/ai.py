"""RAG 问答、文档检索与个人对话接口。"""

from collections.abc import Sequence

from fastapi import APIRouter, Query, Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.common import fail, ok, page_result, utcnow
from app.llm_client import LLMError
from app.models import AiConversation, AiMessage, KbDocument
from app.permissions import Scope, allowed_scope, document_filter, require_club
from app.prompts import NO_HIT_ANSWER, build_messages, is_no_hit_answer
from app.retrieval import search, search_documents
from app.schemas import AiChatPayload
from app.security import CurrentUser, Db, authenticate
from app.serializers import conversation_data, kb_document_data, message_data

router = APIRouter(prefix="/api/ai", tags=["AI 问答"])

HISTORY_MESSAGES = 10
TITLE_LENGTH = 30
UNAVAILABLE = "AI 服务暂时不可用"
NOT_ENABLED = "AI 功能暂未启用"


def own_conversation(
    db: Session, user_id: str, conversation_id: str, lock: bool = False
) -> AiConversation:
    """他人的对话与不存在的对话响应完全一致。"""
    query = select(AiConversation).where(
        AiConversation.id == conversation_id, AiConversation.user_id == user_id
    )
    conversation = db.scalar(query.with_for_update() if lock else query)
    if conversation is None:
        fail(1404, "对话不存在")
    return conversation


def messages_of(db: Session, conversation_id: str) -> Sequence[AiMessage]:
    return db.scalars(
        select(AiMessage)
        .where(AiMessage.conversation_id == conversation_id)
        .order_by(AiMessage.seq)
    ).all()


def usable_history(db: Session, scope: Scope, conversation_id: str) -> list[tuple[str, str]]:
    """最近 10 条消息；引用了当前无权访问或已删除文档的问答轮次整轮丢弃。"""
    recent = list(
        db.scalars(
            select(AiMessage)
            .where(AiMessage.conversation_id == conversation_id)
            .order_by(AiMessage.seq.desc())
            .limit(HISTORY_MESSAGES)
        )
    )[::-1]
    cited = {ref["docId"] for message in recent for ref in message.refs}
    visible = set(
        db.scalars(select(KbDocument.id).where(KbDocument.id.in_(cited), document_filter(scope)))
    )
    history = []
    for question, answer in zip(recent[::2], recent[1::2], strict=False):
        if all(ref["docId"] in visible for ref in answer.refs):
            history += [(question.role, question.content), (answer.role, answer.content)]
    return history


@router.post("/chat")
def chat(payload: AiChatPayload, request: Request):
    sessions, llm = request.app.state.sessions, request.app.state.llm
    settings = request.app.state.settings
    question = payload.question

    with sessions.begin() as db:
        user = authenticate(request, db)
        user_id = user.id
        club_id = payload.club_id
        if payload.conversation_id:
            conversation = own_conversation(db, user_id, payload.conversation_id)
            if club_id and club_id != conversation.club_id:
                fail(1003, "社团范围与当前对话不一致")
            club_id = conversation.club_id
        if club_id:
            require_club(db, club_id)
        if not llm.enabled:
            fail(5000, NOT_ENABLED, 503)
        scope = allowed_scope(db, user)
        chunks = search(db, scope, question, club_id, min_score=settings.kb_min_score)
        history = (
            usable_history(db, scope, payload.conversation_id) if payload.conversation_id else []
        )

    # 调用模型期间不持有数据库事务
    if chunks:
        try:
            answer = llm.chat(build_messages(question, chunks, history)).content
        except LLMError:
            fail(5000, UNAVAILABLE, 503)
    else:
        answer = NO_HIT_ANSWER
    references = []
    if chunks and not is_no_hit_answer(answer):
        titles = {chunk.document_id: chunk.title for chunk in chunks}
        references = [{"docId": doc_id, "title": title} for doc_id, title in titles.items()]

    with sessions.begin() as db:
        now = utcnow()
        if payload.conversation_id:
            conversation = own_conversation(db, user_id, payload.conversation_id, lock=True)
        else:
            conversation = AiConversation(
                user_id=user_id, club_id=club_id, title=question[:TITLE_LENGTH], created_at=now
            )
            db.add(conversation)
        conversation.updated_at = now
        db.flush()
        last = db.scalar(
            select(func.max(AiMessage.seq)).where(AiMessage.conversation_id == conversation.id)
        )
        seq = last or 0
        db.add_all(
            [
                AiMessage(
                    conversation_id=conversation.id,
                    seq=seq + 1,
                    role="user",
                    content=question,
                    refs=[],
                ),
                AiMessage(
                    conversation_id=conversation.id,
                    seq=seq + 2,
                    role="assistant",
                    content=answer,
                    refs=references,
                ),
            ]
        )
        conversation_id = conversation.id
    return ok({"conversationId": conversation_id, "answer": answer, "references": references})


@router.get("/documents/search")
def search_knowledge(
    request: Request,
    db: Db,
    user: CurrentUser,
    keyword: str = "",
    clubId: str = Query("", max_length=36),
):
    text = keyword.strip()
    if not text or len(text) > 200:
        fail(1003, "请输入不超过 200 字的关键词")
    if clubId:
        require_club(db, clubId)
    found = search_documents(
        db,
        allowed_scope(db, user),
        text,
        clubId or None,
        min_score=request.app.state.settings.kb_min_score,
    )
    return ok([kb_document_data(db, item) for item in found])


@router.get("/conversations")
def list_conversations(
    db: Db,
    user: CurrentUser,
    page: int = Query(1, ge=1),
    pageSize: int = Query(10, ge=1, le=100),
):
    query = (
        select(AiConversation)
        .where(AiConversation.user_id == user.id)
        .order_by(AiConversation.updated_at.desc(), AiConversation.id)
    )
    return ok(page_result(db, query, page, pageSize, conversation_data))


@router.get("/conversations/{conversation_id}")
def conversation_detail(conversation_id: str, db: Db, user: CurrentUser):
    conversation = own_conversation(db, user.id, conversation_id)
    return ok(
        {
            **conversation_data(conversation),
            "messages": [message_data(item) for item in messages_of(db, conversation.id)],
        }
    )


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, request: Request):
    with request.app.state.sessions.begin() as db:
        user = authenticate(request, db)
        conversation = own_conversation(db, user.id, conversation_id, lock=True)
        db.execute(delete(AiMessage).where(AiMessage.conversation_id == conversation.id))
        db.delete(conversation)
    return ok()
