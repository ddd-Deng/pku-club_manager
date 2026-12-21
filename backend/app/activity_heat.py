"""活动热度：按北京时间自然日去重，按 UTC 时间戳滚动统计最近 72 小时。"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.orm import Session

from app.models import Activity, ActivityView, Registration
from app.platform_data import BEIJING

HEAT_WINDOW = timedelta(hours=72)


def record_view(db: Session, activity_id: str, user_id: str, now: datetime, from_search: bool):
    """并发打开同一活动也只保留一行。普通访问只更新访问时间，不能续期搜索加分。"""
    entry = insert(ActivityView).values(
        activity_id=activity_id,
        user_id=user_id,
        view_date=now.replace(tzinfo=UTC).astimezone(BEIJING).date(),
        viewed_at=now,
        searched_at=now if from_search else None,
    )
    updates = {"viewed_at": func.greatest(ActivityView.viewed_at, now)}
    if from_search:
        updates["searched_at"] = func.greatest(func.coalesce(ActivityView.searched_at, now), now)
    db.execute(entry.on_duplicate_key_update(**updates))


def activities_with_heat(now: datetime):
    """分别聚合报名和访问，再关联活动，避免多条报名与多条访问交叉相乘。"""
    cutoff = now - HEAT_WINDOW
    registrations = (
        select(Registration.activity_id, func.count().label("recent"))
        .where(
            Registration.status == "registered",
            Registration.created_at.between(cutoff, now),
        )
        .group_by(Registration.activity_id)
        .subquery()
    )
    views = (
        select(
            ActivityView.activity_id,
            func.count().label("visits"),
            func.count(case((ActivityView.searched_at.between(cutoff, now), 1))).label("searches"),
        )
        .where(ActivityView.viewed_at.between(cutoff, now))
        .group_by(ActivityView.activity_id)
        .subquery()
    )
    score = (
        10 * func.coalesce(registrations.c.recent, 0)
        + func.coalesce(views.c.visits, 0)
        + 2 * func.coalesce(views.c.searches, 0)
    ).label("heat_score")
    return (
        select(Activity, score)
        .outerjoin(registrations, registrations.c.activity_id == Activity.id)
        .outerjoin(views, views.c.activity_id == Activity.id)
    )
