from datetime import UTC, date, datetime, time
from typing import Literal, get_args

from fastapi import APIRouter, Query, Response
from sqlalchemy import String, cast, delete, func, literal, or_, select, union_all
from sqlalchemy.dialects.mysql import insert

from app.common import fail, iso, ok, plain_text, utcnow
from app.models import Activity, Club, SearchHistory
from app.platform_data import BEIJING, public_activity_filter
from app.schemas import ActivityType, Category
from app.security import CurrentUser, Db, OptionalUser

router = APIRouter(prefix="/api/search", tags=["搜索"])


def club_matches(keyword: str, category: str):
    query = select(
        literal("club").label("type"),
        Club.id,
        Club.name.label("title"),
        Club.description.label("subtitle"),
        literal(0).label("position"),
    ).where(
        or_(
            Club.name.contains(keyword, autoescape=True),
            Club.description.contains(keyword, autoescape=True),
            cast(Club.tags, String).contains(keyword, autoescape=True),
        )
    )
    return query.where(Club.category == category) if category else query


def utc_boundary(day: date, clock: time) -> datetime:
    """数据库用不带时区的 UTC 保存活动时间。"""
    return datetime.combine(day, clock, BEIJING).astimezone(UTC).replace(tzinfo=None)


def activity_matches(
    keyword: str,
    category: str,
    activity_type: ActivityType | None,
    start_date: date | None,
    end_date: date | None,
):
    query = (
        select(
            literal("activity").label("type"),
            Activity.id,
            Activity.title,
            func.concat(Club.name, " · ", Activity.type).label("subtitle"),
            literal(1).label("position"),
        )
        .join(Club, Club.id == Activity.club_id)
        .where(
            public_activity_filter(),
            or_(
                Activity.title.contains(keyword, autoescape=True),
                Activity.description.contains(keyword, autoescape=True),
            ),
        )
    )
    if category:
        query = query.where(Club.category == category)
    if activity_type:
        query = query.where(Activity.type == activity_type)
    if start_date and start_date > date.min:
        query = query.where(Activity.start_time >= utc_boundary(start_date, time.min))
    if end_date:
        query = query.where(Activity.start_time <= utc_boundary(end_date, time.max))
    return query


@router.get("")
def search(
    response: Response,
    db: Db,
    user: OptionalUser,
    keyword: str = "",
    type: Literal["club", "activity"] | None = None,
    category: str = "",
    activityType: ActivityType | None = None,
    startDate: date | None = None,
    endDate: date | None = None,
    page: int = Query(1, ge=1),
    pageSize: int = Query(10, ge=1, le=100),
):
    keyword = keyword.strip()
    if not keyword or len(keyword) > 200:
        fail(1003, "请输入不超过 200 字的关键词")
    if category == "全部类型":
        category = ""
    if category and category not in get_args(Category):
        fail(1003, "社团分类不合法")
    if startDate and endDate and startDate > endDate:
        fail(1003, "开始日期不能晚于结束日期")

    queries = []
    if type != "activity":
        queries.append(club_matches(keyword, category))
    if type != "club":
        queries.append(activity_matches(keyword, category, activityType, startDate, endDate))
    hits = (union_all(*queries) if len(queries) > 1 else queries[0]).subquery()
    total = db.scalar(select(func.count()).select_from(hits))
    rows = db.execute(
        select(hits)
        .order_by(hits.c.position, hits.c.id)
        .offset((page - 1) * pageSize)
        .limit(pageSize)
    )
    items = [
        {
            "type": row.type,
            "id": row.id,
            "title": row.title,
            "subtitle": plain_text(row.subtitle) if row.type == "club" else row.subtitle,
        }
        for row in rows
    ]
    if user is not None:
        entry = insert(SearchHistory).values(user_id=user.id, keyword=keyword, searched_at=utcnow())
        db.execute(
            entry.on_duplicate_key_update(
                searched_at=func.greatest(SearchHistory.searched_at, entry.inserted.searched_at)
            )
        )
        response.headers["Cache-Control"] = "private, no-store"
    return ok({"list": items, "total": total, "page": page, "pageSize": pageSize})


@router.get("/history")
def list_history(
    response: Response, db: Db, user: CurrentUser, limit: int = Query(10, ge=1, le=100)
):
    entries = db.scalars(
        select(SearchHistory)
        .where(SearchHistory.user_id == user.id)
        .order_by(SearchHistory.searched_at.desc(), SearchHistory.id)
        .limit(limit)
    )
    response.headers["Cache-Control"] = "private, no-store"
    return ok(
        [
            {"id": entry.id, "keyword": entry.keyword, "searchedAt": iso(entry.searched_at)}
            for entry in entries
        ]
    )


@router.delete("/history/{history_id}")
def delete_history(history_id: str, db: Db, user: CurrentUser):
    result = db.execute(
        delete(SearchHistory).where(
            SearchHistory.id == history_id, SearchHistory.user_id == user.id
        )
    )
    if not result.rowcount:
        fail(1404, "历史记录不存在")
    return ok()


@router.delete("/history")
def clear_history(db: Db, user: CurrentUser):
    db.execute(delete(SearchHistory).where(SearchHistory.user_id == user.id))
    return ok()
