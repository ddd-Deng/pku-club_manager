"""Independent usage counters and concurrent reservation on MySQL."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from threading import Barrier

import pytest
from sqlalchemy import select

from app.ai_quota import QuotaExceeded, consume_daily_quota
from app.models import AiDailyUsage

pytestmark = pytest.mark.mysql


def usage_counts(sessions):
    with sessions() as db:
        return {
            (usage.usage_date, usage.user_id): usage.used_count
            for usage in db.scalars(select(AiDailyUsage))
        }


def test_personal_quota_does_not_affect_other_accounts(sessions):
    now = datetime(2026, 12, 8, 5)
    consume_daily_quota(sessions, "u-student", 1, now=now)
    with pytest.raises(QuotaExceeded) as denied:
        consume_daily_quota(sessions, "u-student", 1, now=now)
    assert (denied.value.status, denied.value.code) == (429, 429)
    assert denied.value.message == "今日个人 AI 提问额度已用完，请明天再试"

    consume_daily_quota(sessions, "u-club", 1, now=now)
    consume_daily_quota(sessions, "u-admin", 1, now=now)
    assert usage_counts(sessions) == {
        (now.date(), "u-student"): 1,
        (now.date(), "u-club"): 1,
        (now.date(), "u-admin"): 1,
    }


def test_personal_quota_resets_at_midnight_in_beijing(sessions):
    before_midnight = datetime(2026, 12, 8, 15, 59, 59)
    after_midnight = datetime(2026, 12, 8, 16)
    consume_daily_quota(sessions, "u-student", 1, now=before_midnight)
    with pytest.raises(QuotaExceeded):
        consume_daily_quota(sessions, "u-student", 1, now=before_midnight)
    consume_daily_quota(sessions, "u-student", 1, now=after_midnight)

    assert usage_counts(sessions) == {
        (date(2026, 12, 8), "u-student"): 1,
        (date(2026, 12, 9), "u-student"): 1,
    }


def test_concurrent_first_day_requests_stop_at_the_personal_limit(sessions):
    now = datetime(2026, 12, 8, 5)
    request_count, limit = 12, 5
    barrier = Barrier(request_count)

    def attempt(_):
        barrier.wait(timeout=10)
        try:
            consume_daily_quota(sessions, "u-student", limit, now=now)
        except QuotaExceeded:
            return False
        return True

    with ThreadPoolExecutor(max_workers=request_count) as pool:
        results = list(pool.map(attempt, range(request_count)))
    assert results.count(True) == limit
    assert usage_counts(sessions) == {(now.date(), "u-student"): limit}
