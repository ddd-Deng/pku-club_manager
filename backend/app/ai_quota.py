"""Reserve one AI model call from an account's Beijing-calendar day."""

from datetime import datetime, time, timedelta

from sqlalchemy import update
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.orm import Session, sessionmaker

from app.common import BusinessError, iso, utcnow
from app.models import AiDailyUsage


class QuotaExceeded(BusinessError):
    def __init__(self) -> None:
        super().__init__(429, "今日个人 AI 提问额度已用完，请明天再试", status=429)


def daily_balance(db: Session, user_id: str, limit: int, now: datetime) -> dict:
    day = (now + timedelta(hours=8)).date()
    entry = db.get(AiDailyUsage, (day, user_id))
    used = entry.used_count if entry else 0
    reset = datetime.combine(day + timedelta(days=1), time.min) - timedelta(hours=8)
    return {"limit": limit, "used": used, "remaining": max(0, limit - used), "resetsAt": iso(reset)}


def consume_daily_quota(
    sessions: sessionmaker[Session], user_id: str, user_limit: int, *, now: datetime | None = None
) -> None:
    """`now` uses the application's naive UTC convention."""
    usage_date = ((now if now is not None else utcnow()) + timedelta(hours=8)).date()
    usage = AiDailyUsage.__table__
    with sessions.begin() as db:
        create = insert(usage).values(usage_date=usage_date, user_id=user_id, used_count=0)
        db.execute(create.on_duplicate_key_update(used_count=usage.c.used_count))
        result = db.execute(
            update(usage)
            .where(
                usage.c.usage_date == usage_date,
                usage.c.user_id == user_id,
                usage.c.used_count < user_limit,
            )
            .values(used_count=usage.c.used_count + 1)
        )
        if result.rowcount != 1:
            raise QuotaExceeded()
