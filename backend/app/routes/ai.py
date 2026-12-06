"""RAG 问答、文档检索与个人对话接口。"""

import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import NoReturn

from fastapi import APIRouter, Query, Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from app import audit
from app.common import BusinessError, fail, ok, page_result, utcnow
from app.llm_client import LLMError
from app.models import AiConversation, AiMessage, KbDocument
from app.permissions import Scope, allowed_scope, document_filter, require_club
from app.platform_data import Source, collect, visible_refs
from app.prompts import NO_HIT_ANSWER, build_messages, is_no_hit_answer, split_citation
from app.retrieval import Chunk, retrieve, search_documents
from app.schemas import AiChatPayload
from app.security import CurrentUser, Db, authenticate
from app.serializers import conversation_data, kb_document_data, message_data, public_references

router = APIRouter(prefix="/api/ai", tags=["AI 问答"])

HISTORY_MESSAGES = 10
# 追问拼接后的检索词总长度上限
FOLLOWUP_QUERY_LIMIT = 200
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


def usable_messages(db: Session, scope: Scope, conversation_id: str) -> Sequence[AiMessage]:
    """最近 10 条消息中，位于第一个失效轮次之前的部分。

    当时送入过模型的文档（无论回答是否标注引用）有任一当前无权访问或已删除，
    该轮以及它之后的全部轮次都不再发给模型：
    后续回答可能复述过其中内容。截断点按整个对话判断，失效轮次滑出最近 10 条后仍然有效。
    """
    messages = messages_of(db, conversation_id)
    refs = [ref for message in messages for ref in message.refs]
    cited = {ref["docId"] for ref in refs if "docId" in ref}
    visible = set(
        db.scalars(select(KbDocument.id).where(KbDocument.id.in_(cited), document_filter(scope)))
    )
    # 平台来源（社团、活动、公告、招新）：已删除、已下架或所属社团不存在同样视为失效
    platform_alive = visible_refs(db, refs)

    def still_visible(ref: dict) -> bool:
        if "docId" in ref:
            return ref["docId"] in visible
        return (ref.get("type"), ref.get("id")) in platform_alive

    usable = 0
    for answer in messages[1::2]:
        if not all(still_visible(ref) for ref in answer.refs):
            break
        usable += 2
    window_start = max(len(messages) - HISTORY_MESSAGES, 0)
    return messages[window_start:usable]


def previous_sourced_question(messages: Sequence[AiMessage]) -> str | None:
    """上一轮（最后一问一答）的用户问题；上一轮的助手消息没有来源时返回 None。

    messages 必须是 usable_messages 截断之后的部分。助手消息的 refs 为空表示那一轮没有送入
    任何来源，或模型回答了“资料中没有相关信息”，这样的问题不能代表当前追问的话题。
    """
    if len(messages) < 2:
        return None
    question, answer = messages[-2], messages[-1]
    if question.role != "user" or answer.role != "assistant" or not answer.refs:
        return None
    return question.content


def followup_query(question: str, previous: str | None, max_chars: int) -> str:
    """检索用的查询词：短追问前面拼上上一轮的用户问题，使“那地点呢”能命中资料。

    previous 来自 previous_sourced_question：服务端保存的、历史截断之后仍可用、且上一轮有来源
    的最近一条用户问题，所以被截断的轮次不会参与拼接；客户端无法传入历史。总长度不超过
    FOLLOWUP_QUERY_LIMIT（超出时截短上一轮问题，当前问题保持完整）。
    只用于检索，不改变送入提示词的问题原文，也不改变保存的消息。
    """
    if not previous or len(question) > max_chars:
        return question
    room = FOLLOWUP_QUERY_LIMIT - len(question) - 1
    return f"{previous[:room]} {question}" if room > 0 else question


@dataclass
class ChatPlan:
    """“准备”阶段的结果：鉴权、权限范围、检索、历史都已完成，之后不再持有数据库连接。"""

    sessions: sessionmaker[Session]
    payload: AiChatPayload
    user_id: str
    club_id: str | None
    chunks: list[Chunk]
    sources: list[Source]
    history: list[tuple[str, str]]
    now: datetime
    model: str
    started: float

    @property
    def needs_model(self) -> bool:
        return bool(self.chunks or self.sources)

    @property
    def source_count(self) -> int:
        return len(self.chunks) + len(self.sources)

    def messages(self) -> list[dict[str, str]]:
        return build_messages(
            self.payload.question, self.chunks, self.history, self.sources, self.now
        )

    def log(self, status: audit.Status, **fields) -> None:
        """写一条审计；调用方保证每次问答只调用一次。"""
        audit.record(
            self.sessions,
            user_id=self.user_id,
            action="chat",
            club_id=self.club_id,
            question_length=len(self.payload.question),
            # 送入模型的来源总数（知识库片段 + 平台来源）；ref_doc_ids 只记录知识库文档
            hit_count=self.source_count,
            ref_doc_ids=list(dict.fromkeys(chunk.document_id for chunk in self.chunks)),
            model=self.model if self.needs_model else None,
            status=status,
            latency_ms=audit.elapsed_ms(self.started),
            **{"conversation_id": self.payload.conversation_id, **fields},
        )


def prepare_chat(request: Request, payload: AiChatPayload) -> ChatPlan:
    """问答的共享“准备”：/chat 与 /chat/stream 都经由这里，权限逻辑只有这一份。

    鉴权、对话归属、社团范围、AI 是否启用、权限范围、历史校验、检索与平台数据都在这里完成；
    失败抛 BusinessError。返回时数据库事务已结束。
    """
    sessions, llm = request.app.state.sessions, request.app.state.llm
    settings = request.app.state.settings
    question = payload.question
    started = time.monotonic()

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
            audit.record(
                sessions,
                user_id=user_id,
                action="chat",
                status="error",
                error_code=5000,
                club_id=club_id,
                conversation_id=payload.conversation_id,
                question_length=len(question),
                latency_ms=audit.elapsed_ms(started),
            )
            fail(5000, NOT_ENABLED, 503)
        scope = allowed_scope(db, user)
        usable = (
            usable_messages(db, scope, payload.conversation_id) if payload.conversation_id else []
        )
        history = [(message.role, message.content) for message in usable]
        # 知识库检索与平台数据的触发规则都用拼接后的查询词：追问“那公告呢”同样依赖上一轮的主题；
        # 上一轮没有来源时不拼接
        query = followup_query(
            question, previous_sourced_question(usable), settings.kb_followup_max_chars
        )
        chunks = retrieve(db, scope, query, club_id, settings.kb_top_k, settings.kb_min_score)
        now = utcnow()
        # 平台数据不接收用户：任何角色得到的结果相同
        sources = collect(db, query, club_id, now)

    return ChatPlan(
        sessions, payload, user_id, club_id, chunks, sources, history, now, llm.model, started
    )


def model_failed(plan: ChatPlan, **usage) -> NoReturn:
    """模型调用失败（含流式中途失败）：记一条审计并返回 5000。"""
    plan.log("error", error_code=5000, **usage)
    fail(5000, UNAVAILABLE, 503)


def finish_chat(plan: ChatPlan, content: str | None, usage: dict) -> dict:
    """问答的共享“收尾”：解析引用、保存一问一答、写审计，返回响应数据。

    content 为模型的完整原文；没有送入任何来源（未调用模型）时为 None。
    失败时记审计并抛 BusinessError。每次问答审计恰好一条。
    """
    payload, chunks, sources = plan.payload, plan.chunks, plan.sources
    answer, cited = NO_HIT_ANSWER, []
    if plan.needs_model:
        answer, cited = split_citation(content or "", plan.source_count)
        if not answer:  # 只有引用行，等同于内容为空
            model_failed(plan, **usage)
    seen, references = [], []
    if plan.needs_model and not is_no_hit_answer(answer):
        # 编号与送入模型的顺序一致：先知识库片段，再平台来源；同一来源只记一次
        numbered = [("document", chunk.document_id, chunk.title, None) for chunk in chunks]
        numbered += [(source.type, source.id, source.title, source.club_id) for source in sources]
        # 解析不到有效编号时退回显示全部来源
        shown = {numbered[number - 1][:2] for number in cited} or {item[:2] for item in numbered}
        # 入库保留全部送入过模型的来源供历史权限校验；对外只返回被引用的部分
        for kind, ident, title, owner in dict.fromkeys(numbered):
            ref = {"type": kind, "title": title, "cited": (kind, ident) in shown}
            ref |= {"docId": ident} if kind == "document" else {"id": ident, "clubId": owner}
            seen.append(ref)
        references = public_references(seen)

    try:
        conversation_id = save_turn(
            plan.sessions, payload, plan.user_id, plan.club_id, answer, seen
        )
    except BusinessError as error:  # 例如调用模型期间对话已被删除
        plan.log("error", error_code=error.code, **usage)
        raise
    plan.log("ok" if plan.needs_model else "no_hit", conversation_id=conversation_id, **usage)
    return {"conversationId": conversation_id, "answer": answer, "references": references}


@router.post("/chat")
def chat(payload: AiChatPayload, request: Request):
    plan = prepare_chat(request, payload)
    # 调用模型期间不持有数据库事务
    content, usage = None, {}
    if plan.needs_model:
        try:
            result = request.app.state.llm.chat(plan.messages())
        except LLMError:
            model_failed(plan)
        content = result.content
        usage = {
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
        }
    return ok(finish_chat(plan, content, usage))


def save_turn(sessions, payload: AiChatPayload, user_id, club_id, answer, references) -> str:
    """保存一问一答，返回对话 id。"""
    question = payload.question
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
    return conversation_id


@router.get("/documents/search")
def search_knowledge(
    request: Request,
    db: Db,
    user: CurrentUser,
    keyword: str = "",
    clubId: str = Query("", max_length=36),
):
    started = time.monotonic()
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
    audit.record(
        request.app.state.sessions,
        user_id=user.id,
        action="search",
        status="ok" if found else "no_hit",
        club_id=clubId or None,
        question_length=len(text),
        hit_count=len(found),
        ref_doc_ids=[item.id for item in found],
        latency_ms=audit.elapsed_ms(started),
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
    sessions, started = request.app.state.sessions, time.monotonic()
    with sessions.begin() as db:
        user = authenticate(request, db)
        conversation = own_conversation(db, user.id, conversation_id, lock=True)
        user_id, club_id = user.id, conversation.club_id
        db.execute(delete(AiMessage).where(AiMessage.conversation_id == conversation.id))
        db.delete(conversation)
    audit.record(
        sessions,
        user_id=user_id,
        action="conversation_delete",
        status="ok",
        club_id=club_id,
        conversation_id=conversation_id,
        latency_ms=audit.elapsed_ms(started),
    )
    return ok()
