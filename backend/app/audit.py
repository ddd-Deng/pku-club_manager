"""AI 调用审计：唯一写入入口。只记录 id、数字和枚举值，不记录任何内容文本。"""

import logging
import re
import time
from collections.abc import Iterable
from typing import Literal

from sqlalchemy.orm import Session, sessionmaker

from app.models import AiAuditLog, Club

logger = logging.getLogger(__name__)

Action = Literal["chat", "search", "kb_upload", "kb_delete", "conversation_delete"]
Status = Literal["ok", "no_hit", "denied", "error"]
ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,36}")


def safe_id(value: str | None) -> str | None:
    """club_id 等可能来自请求；不像 id 的值一律丢弃，避免把任意文本写进审计表。"""
    return value if value and ID_PATTERN.fullmatch(value) else None


def elapsed_ms(started: float) -> int:
    """started 为 time.monotonic() 的取值。"""
    return int((time.monotonic() - started) * 1000)


def existing_club_id(sessions: sessionmaker[Session], club_id: str | None) -> str | None:
    """越权请求中的 clubId 由调用者任意填写；只有确实存在的社团 id 才记录。"""
    if not safe_id(club_id):
        return None
    try:
        with sessions() as db:
            return db.get(Club, club_id) and club_id
    except Exception as exc:
        logger.error("审计写入失败：%s", type(exc).__name__)
        return None


def record(
    sessions: sessionmaker[Session],
    *,
    user_id: str,
    action: Action,
    status: Status,
    club_id: str | None = None,
    conversation_id: str | None = None,
    error_code: int | None = None,
    hit_count: int = 0,
    ref_doc_ids: Iterable[str] = (),
    question_length: int = 0,
    model: str | None = None,
    latency_ms: int = 0,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
) -> None:
    """用独立会话单独提交，业务事务回滚时记录仍保留；写入失败不影响主流程。"""
    try:
        with sessions.begin() as db:
            db.add(
                AiAuditLog(
                    user_id=user_id,
                    action=action,
                    status=status,
                    club_id=safe_id(club_id),
                    conversation_id=safe_id(conversation_id),
                    error_code=error_code,
                    hit_count=hit_count,
                    ref_doc_ids=[item for item in ref_doc_ids if safe_id(item)],
                    question_length=question_length,
                    model=model[:100] if model else None,
                    latency_ms=latency_ms,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                )
            )
    except Exception as exc:
        # 异常详情可能包含 SQL 参数，只记录类型
        logger.error("审计写入失败：%s", type(exc).__name__)
