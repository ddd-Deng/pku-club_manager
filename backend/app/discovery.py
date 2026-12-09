"""把用户主动输入的需求翻译成筛选条件。模型没有数据库查询或执行权限。"""

import json
import time
from typing import Annotated, TypeVar

from fastapi import Request
from pydantic import Field, ValidationError

from app import audit
from app.ai_quota import QuotaExceeded, consume_daily_quota
from app.common import fail
from app.llm_client import LLMError
from app.schemas import Payload
from app.security import authenticate

Question = Annotated[str, Field(min_length=1, max_length=500)]
Result = TypeVar("Result", bound=Payload)


def interpret(
    request: Request, question: str, instructions: str, context: dict, schema: type[Result]
) -> Result:
    sessions, model = request.app.state.sessions, request.app.state.llm
    with sessions.begin() as db:
        actor = authenticate(request, db).id
    start = time.monotonic()

    def log(status, **fields):
        audit.record(
            sessions,
            user_id=actor,
            action="search",
            status=status,
            question_length=len(question),
            latency_ms=audit.elapsed_ms(start),
            **fields,
        )

    if not model.enabled:
        log("error", error_code=5000)
        fail(5000, "AI 功能暂未启用", 503)
    try:
        consume_daily_quota(sessions, actor, request.app.state.settings.llm_user_daily_limit)
    except QuotaExceeded:
        log("denied", error_code=429)
        raise
    messages = [
        {
            "role": "system",
            "content": instructions
            + " 只输出 JSON 对象，遵循下列 JSON Schema，缺省字段可省略，不写 null。"
            + json.dumps(schema.model_json_schema(by_alias=True), ensure_ascii=False),
        },
        {
            "role": "user",
            "content": json.dumps({"question": question, **context}, ensure_ascii=False),
        },
    ]
    try:
        reply = model.chat(messages)
        content = reply.content.strip()
        if content.startswith("```json\n") and content.endswith("\n```"):
            content = content.removeprefix("```json\n").removesuffix("\n```")
        result = schema.model_validate_json(content)
    except (LLMError, ValidationError):
        log("error", model=model.model, error_code=5000)
        fail(5000, "AI 未能解析这次需求，请换个说法或稍后重试", 503)
    log(
        "ok",
        model=model.model,
        prompt_tokens=reply.prompt_tokens,
        completion_tokens=reply.completion_tokens,
    )
    return result
