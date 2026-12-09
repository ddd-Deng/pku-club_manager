"""RAG 问答、文档检索与个人对话接口。"""

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import NoReturn

import anyio
from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from app import audit
from app.ai_quota import QuotaExceeded, consume_daily_quota, daily_balance
from app.common import BusinessError, fail, ok, page_result, utcnow
from app.documents import join_text_chunks
from app.llm_client import ChatModel, LLMError, is_truncated
from app.models import AiConversation, AiMessage, KbChunk, KbDocument
from app.permissions import Scope, allowed_scope, chunk_filter, document_filter, require_club
from app.platform_data import Source, collect, public_source, visible_refs
from app.prompts import NO_HIT_ANSWER, build_messages, is_no_hit_answer, split_citation
from app.retrieval import Chunk, retrieve, retrieve_document, search_documents
from app.schemas import AiChatPayload
from app.security import CurrentUser, Db, authenticate
from app.serializers import conversation_data, kb_document_data, message_data, public_references
from app.stream_text import CitationHold

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/ai", tags=["AI 问答"])

HISTORY_MESSAGES = 10
# 追问拼接后的检索词总长度上限
FOLLOWUP_QUERY_LIMIT = 200
TITLE_LENGTH = 30
# 流式等待模型出字时，每隔这么久发一行 SSE 注释作为心跳
HEARTBEAT_SECONDS = 15
# 流结束时等待读取上游的任务退出的最长时间
PUMP_CLOSE_SECONDS = 2
# 审计里 error_code=499 表示客户端中断（流式回答中途断开）
CLIENT_CLOSED = 499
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
    logged: bool = False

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

    def log(self, status: audit.Status, *, prompt_sent: bool = True, **fields) -> None:
        """写一条审计；每次问答至多一条，重复调用被忽略。"""
        if self.logged:
            return
        self.logged = True
        audit.record(
            self.sessions,
            user_id=self.user_id,
            action="chat",
            club_id=self.club_id,
            question_length=len(self.payload.question),
            # 送入模型的来源总数（知识库片段 + 平台来源）；ref_doc_ids 只记录知识库文档
            hit_count=self.source_count if prompt_sent else 0,
            ref_doc_ids=list(dict.fromkeys(chunk.document_id for chunk in self.chunks))
            if prompt_sent
            else [],
            model=self.model if prompt_sent and self.needs_model else None,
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
        scope = allowed_scope(db, user)
        now = utcnow()
        selected = None
        if payload.platform_source:
            source = payload.platform_source
            selected = public_source(db, source.type, source.id, club_id, now)
            if selected is None:
                fail(1404, "来源不存在或不可查看")
        chunks = (
            retrieve_document(
                db,
                scope,
                question,
                payload.document_id,
                club_id,
                settings.kb_top_k,
                settings.kb_min_score,
            )
            if payload.document_id
            else None
        )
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
        usable = (
            usable_messages(db, scope, payload.conversation_id) if payload.conversation_id else []
        )
        history = [(message.role, message.content) for message in usable]
        if selected:
            chunks, sources = [], [selected]
        else:
            # 使用上一轮问题的主题匹配短追问，例如“那公告呢”。
            query = followup_query(
                question, previous_sourced_question(usable), settings.kb_followup_max_chars
            )
            if chunks is None:
                chunks = retrieve(
                    db, scope, query, club_id, settings.kb_top_k, settings.kb_min_score
                )
            sources = collect(db, query, club_id, now)

    return ChatPlan(
        sessions, payload, user_id, club_id, chunks, sources, history, now, llm.model, started
    )


def prepare_model_call(plan: ChatPlan, user_limit: int) -> list[dict[str, str]]:
    """构造提示词后占用一次额度；读取模型期间不持有数据库事务。"""
    messages = plan.messages()
    consume_daily_quota(plan.sessions, plan.user_id, user_limit)
    return messages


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
        anchors = {}
        for number in cited:
            if number <= len(chunks):
                chunk = chunks[number - 1]
                if chunk.chunk_index is not None:
                    anchors.setdefault(chunk.document_id, chunk.chunk_index)
        # 入库保留全部送入过模型的来源供历史权限校验；对外只返回被引用的部分
        for kind, ident, title, owner in dict.fromkeys(numbered):
            ref = {"type": kind, "title": title, "cited": (kind, ident) in shown}
            ref |= {"docId": ident} if kind == "document" else {"id": ident, "clubId": owner}
            if kind == "document" and ident in anchors:
                ref["chunkIndex"] = anchors[ident]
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
            messages = prepare_model_call(plan, request.app.state.settings.llm_user_daily_limit)
            result = request.app.state.llm.chat(messages)
        except QuotaExceeded as error:
            plan.log("denied", prompt_sent=False, error_code=error.code)
            raise
        except SQLAlchemyError:
            plan.log("error", prompt_sent=False, error_code=5000)
            raise
        except LLMError:
            model_failed(plan)
        content = result.content
        usage = {
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
        }
    return ok(finish_chat(plan, content, usage))


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def blocking(function: Callable, *args, **kwargs):
    """在线程池里执行同步的数据库收尾；被取消时也要做完，避免保存和审计各丢一半。"""
    with anyio.CancelScope(shield=True):
        return await run_in_threadpool(partial(function, *args, **kwargs))


async def pump_model(
    llm: ChatModel, messages: Sequence[dict[str, str]], queue: asyncio.Queue, started: asyncio.Event
) -> None:
    """把上游的流读进队列，使主循环可以在等待期间发心跳；错误作为队列里的一项传出。"""
    try:
        started.set()
        async for chunk in llm.stream(messages):
            await queue.put(chunk)
        await queue.put(None)
    except Exception as error:
        await queue.put(error)


async def chat_events(llm: ChatModel, plan: ChatPlan, user_limit: int) -> AsyncIterator[str]:
    """/chat/stream 的事件流。流开始后的失败只能用 error 事件表达；审计恰好一条。"""
    usage: dict = {}
    finish_reason = None
    hold, parts = CitationHold(), []
    queue: asyncio.Queue = asyncio.Queue()
    pump_started = asyncio.Event()
    pump = None
    try:
        yield sse(
            "status",
            {
                "stage": "retrieved",
                "docCount": len(plan.chunks),
                "platformCount": len(plan.sources),
            },
        )
        messages = await run_in_threadpool(prepare_model_call, plan, user_limit)
        pump = asyncio.create_task(pump_model(llm, messages, queue, pump_started))
        yield sse("status", {"stage": "generating"})
        while True:
            try:
                item = await asyncio.wait_for(queue.get(), HEARTBEAT_SECONDS)
            except TimeoutError:
                yield ": ping\n\n"
                continue
            if item is None:
                break
            if isinstance(item, Exception):
                raise item
            if item.text:
                parts.append(item.text)
                if delta := hold.feed(item.text):
                    yield sse("delta", {"text": delta})
            else:
                finish_reason = item.finish_reason
                usage = {
                    "prompt_tokens": item.prompt_tokens,
                    "completion_tokens": item.completion_tokens,
                }
        data = await blocking(finish_chat, plan, "".join(parts), usage)
        yield sse("done", {**data, "truncated": is_truncated(finish_reason)})
    except LLMError:
        try:
            await blocking(model_failed, plan, **usage)
        except BusinessError as error:
            yield sse("error", {"code": error.code, "message": error.message})
    except QuotaExceeded as error:
        await blocking(plan.log, "denied", prompt_sent=False, error_code=error.code)
        yield sse("error", {"code": error.code, "message": error.message})
    except BusinessError as error:  # finish_chat 已经记过审计
        yield sse("error", {"code": error.code, "message": error.message})
    except (GeneratorExit, asyncio.CancelledError):
        # 客户端中途断开：不保存回答；同步写审计，此时不能再等待
        plan.log("error", prompt_sent=pump_started.is_set(), error_code=CLIENT_CLOSED)
        raise
    except Exception as error:
        logger.error("流式问答异常：%s", type(error).__name__)
        plan.log("error", prompt_sent=pump_started.is_set(), error_code=5000)
        yield sse("error", {"code": 5000, "message": UNAVAILABLE})
    finally:
        if pump is not None:
            pump.cancel()
            # 等读取任务真正结束，使上游连接在响应收尾前就已关闭；
            # 即使正在被取消也要等，但最多 PUMP_CLOSE_SECONDS 秒
            with anyio.CancelScope(shield=True), anyio.move_on_after(PUMP_CLOSE_SECONDS):
                await asyncio.gather(pump, return_exceptions=True)


class EventStreamResponse(StreamingResponse):
    """发送中途失败（例如客户端断开）时立刻关闭事件生成器，使审计和上游连接及时收尾。"""

    async def stream_response(self, send) -> None:
        try:
            await super().stream_response(send)
        finally:
            with anyio.CancelScope(shield=True):
                await self.body_iterator.aclose()


@router.post("/chat/stream")
async def chat_stream(payload: AiChatPayload, request: Request):
    """流式问答。校验、权限、检索都在流开始前完成，失败仍返回 JSON 信封；
    没有来源（不调用模型）时也直接返回 JSON；只有要调用模型时才返回 text/event-stream。"""
    plan = await run_in_threadpool(prepare_chat, request, payload)
    if not plan.needs_model:
        return ok(await run_in_threadpool(finish_chat, plan, None, {}))
    return EventStreamResponse(
        chat_events(request.app.state.llm, plan, request.app.state.settings.llm_user_daily_limit),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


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


@router.get("/documents")
def browse_documents(
    response: Response,
    db: Db,
    user: CurrentUser,
    clubId: str = Query("", max_length=36),
    page: int = Query(1, ge=1),
    pageSize: int = Query(10, ge=1, le=100),
):
    if clubId:
        require_club(db, clubId)
    clause = document_filter(allowed_scope(db, user), clubId or None)
    query = select(KbDocument).where(clause).order_by(KbDocument.created_at.desc(), KbDocument.id)
    response.headers["Cache-Control"] = "private, no-store"
    return ok(page_result(db, query, page, pageSize, lambda item: kb_document_data(db, item)))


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


@router.get("/quota")
def quota(request: Request, response: Response, db: Db, user: CurrentUser):
    response.headers["Cache-Control"] = "private, no-store"
    return ok(daily_balance(db, user.id, request.app.state.settings.llm_user_daily_limit, utcnow()))


@router.get("/documents/{document_id}/content")
def document_content(
    document_id: str,
    response: Response,
    db: Db,
    user: CurrentUser,
    chunkIndex: int | None = Query(None, ge=0),
):
    scope = allowed_scope(db, user)
    chunks = db.execute(
        select(KbChunk.content, KbChunk.chunk_index)
        .select_from(KbDocument)
        .outerjoin(KbChunk, and_(KbChunk.document_id == KbDocument.id, chunk_filter(scope)))
        .where(KbDocument.id == document_id, document_filter(scope))
        .order_by(KbChunk.chunk_index)
    ).all()
    if not chunks:
        fail(1404, "文档不存在")
    response.headers["Cache-Control"] = "private, no-store"
    texts = [row.content for row in chunks if row.content is not None]
    result = {"content": join_text_chunks(texts)}
    if chunkIndex is not None:
        for i, row in enumerate(chunks):
            if row.chunk_index == chunkIndex:
                # JS 字符串切片按 UTF-16 索引；从片段序号定位，重复文本也能准确命中。
                prefix = join_text_chunks(texts[: i + 1])
                end = len(prefix.encode("utf-16-le")) // 2
                result["highlight"] = {
                    "start": end - len(row.content.encode("utf-16-le")) // 2,
                    "end": end,
                }
                break
    return ok(result)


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
