"""活动的可见性条件：活动接口与（以后的）AI 问答共用，不得另写更宽松的规则。

- 已发布和已结束的活动对所有人可见（包含未登录）；
- 草稿和已下架只有管理者可见，由路由按角色判断，本模块只提供状态集合；
- 已软删除的活动对任何人都不存在。
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from typing import Literal

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import Session

from app.common import fail, iso, plain_text
from app.models import Activity, Club, Notice, Recruitment
from app.serializers import club_data, registration_count
from app.site_guide import GUIDE_CHARS, SECTION_IDS, match

PUBLIC_STATUSES = ("published", "finished")
HIDDEN_STATUSES = ("draft", "unpublished")


def live_activity() -> ColumnElement[bool]:
    """未被软删除。"""
    return Activity.deleted_at.is_(None)


def activity_status_filter(status: str | None) -> ColumnElement[bool]:
    """列表的状态条件：未指定状态时只含匿名可见的状态。"""
    return Activity.status == status if status else Activity.status.in_(PUBLIC_STATUSES)


def upcoming_activity_filter(now: datetime) -> ColumnElement[bool]:
    """近期活动：已发布、尚未开始、未删除。"""
    return and_(Activity.status == "published", Activity.start_time >= now, live_activity())


# ---- 供 AI 问答使用的平台数据 ----------------------------------------------
# 只取匿名即可看到的内容：函数不接收用户，任何角色（含社长和 admin）得到的结果相同。
# 个人数据（成员名单、申请、报名人员、通知、场地预约）不在这里读取。

BEIJING = timezone(timedelta(hours=8))
TYPE_LABELS = {
    "club": "社团",
    # 不以“社团”开头：避免与“类型：社团”的计数和匹配混淆
    "club_list": "全部社团名单",
    "activity": "活动",
    "notice": "社团公告",
    "recruitment": "招新",
    "guide": "网站使用说明",
}

# 每类的条数与每条正文字数上限；总字数封顶，超出时丢弃排在后面的来源
CLUB_LIMIT, ACTIVITY_LIMIT, NOTICE_LIMIT, RECRUITMENT_LIMIT = 5, 5, 5, 3
CLUB_DESCRIPTION_CHARS, CLUB_INTRODUCTION_CHARS = 200, 300
ACTIVITY_DESCRIPTION_CHARS, NOTICE_CHARS, RECRUITMENT_CHARS = 200, 300, 300
TOTAL_CHARS = 4000
# 社团名单：命中的社团超过 CLUB_LIMIT 时，另附一份只含名称和分类的名单（最多列出这么多个），
# 让“有哪些社团”能说全；详细介绍仍只带前 CLUB_LIMIT 个
DIRECTORY_LIMIT = 50
DIRECTORY_ID = "club-directory"
DIRECTORY_TITLE = "全部社团名单"

# 触发词。“社团”只是泛指；具体社团由名称、标签、分类名识别
CLUB_WORDS = ("社团",)
ACTIVITY_WORDS = ("活动", "近期", "最近", "即将", "报名", "讲座", "比赛")
PAST_WORDS = ("往期", "过去", "之前", "已结束", "历史", "结束的")
NOTICE_WORDS = ("公告", "通知")
RECRUITMENT_WORDS = ("招新", "招募", "纳新")
MIN_TAG_CHARS = 2


@dataclass(frozen=True)
class Source:
    type: str
    id: str
    title: str
    text: str
    club_id: str | None = None


def public_activity_filter() -> ColumnElement[bool]:
    """匿名可见的活动：已发布或已结束，且未删除。"""
    return and_(live_activity(), Activity.status.in_(PUBLIC_STATUSES))


def discover_activities(db: Session, keyword, category, activity_type, start, end, page, page_size):
    query = (
        select(Activity, Club.name)
        .join(Club, Club.id == Activity.club_id)
        .where(public_activity_filter())
    )
    if keyword:
        query = query.where(
            or_(
                Activity.title.contains(keyword, autoescape=True),
                Activity.description.contains(keyword, autoescape=True),
                Club.name.contains(keyword, autoescape=True),
            )
        )
    if category:
        query = query.where(Club.category == category)
    if activity_type:
        query = query.where(Activity.type == activity_type)
    if start:
        query = query.where(
            Activity.start_time
            >= start.replace(tzinfo=BEIJING).astimezone(UTC).replace(tzinfo=None)
        )
    if end:
        query = query.where(
            Activity.start_time < end.replace(tzinfo=BEIJING).astimezone(UTC).replace(tzinfo=None)
        )
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(
        query.order_by(Activity.start_time, Activity.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return {
        "list": [
            {
                "id": item.id,
                "title": item.title,
                "clubName": name,
                "location": item.location,
                "startTime": iso(item.start_time),
                "endTime": iso(item.end_time),
            }
            for item, name in rows
        ],
        "total": total,
        "page": page,
        "pageSize": page_size,
    }


def recommend_public_clubs(
    db: Session, interests: list[str], avoid: list[str], upcoming: bool, now: datetime
):
    """按匹配到的不同兴趣数排序。理由只摘录公开字段，近期定义为未来 30 天。"""
    events = db.scalars(
        select(Activity)
        .where(upcoming_activity_filter(now), Activity.start_time < now + timedelta(days=30))
        .order_by(Activity.start_time, Activity.id)
    )
    by_club = {}
    for event in events:
        by_club.setdefault(event.club_id, []).append(event)
    ranked = []
    for club in db.scalars(select(Club).order_by(Club.id)):
        activities = by_club.get(club.id, [])
        if upcoming and not activities:
            continue
        fields = [
            ("名称", club.name),
            ("标签", "、".join(club.tags)),
            ("分类", club.category),
            ("简介", plain_text(club.description)),
            ("介绍", plain_text(club.introduction)),
        ]
        fields.extend(("近期活动", event.title) for event in activities)
        if any(term.casefold() in value.casefold() for term in avoid for _, value in fields):
            continue
        reasons = []
        for term in dict.fromkeys(interests):
            for label, value in fields:
                pos = value.lower().find(term.lower())
                if pos >= 0:
                    excerpt = value[max(0, pos - 24) : pos + len(term) + 48]
                    reasons.append({"interest": term, "field": label, "quote": excerpt})
                    break
        if not reasons and (interests or not upcoming):
            continue
        event = activities[0] if activities else None
        ranked.append(
            {
                "id": club.id,
                "name": club.name,
                "reasons": reasons,
                "activity": {
                    "id": event.id,
                    "title": event.title,
                    "startTime": iso(event.start_time),
                }
                if event
                else None,
            }
        )
    ranked.sort(key=lambda row: -len(row["reasons"]))
    return ranked[:3]


def beijing(value: datetime) -> str:
    """库中为不带时区的 UTC 时间，给模型看的一律转成北京时间。"""
    return value.replace(tzinfo=UTC).astimezone(BEIJING).strftime("%Y-%m-%d %H:%M")


def clip(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def _contains(text: str, words: Iterable[str]) -> bool:
    return any(word in text for word in words)


def _club_source(db: Session, club: Club) -> Source:
    data = club_data(db, club)
    meta = (
        f"分类：{data['category']}；成立日期：{data['foundedAt']}；"
        f"标签：{'、'.join(data['tags'])}；成员人数：{data['memberCount']}"
    )
    text = f"{meta}\n简介：{clip(data['description'], CLUB_DESCRIPTION_CHARS)}"
    if data["introduction"]:
        text += f"\n详细介绍：{clip(data['introduction'], CLUB_INTRODUCTION_CHARS)}"
    return Source("club", club.id, plain_text(club.name), text, club.id)


def _directory_source(clubs: list[Club]) -> Source:
    """所有命中社团的名称与分类，一行一个；只含匿名可见的公开信息，不含成员或申请数据。"""
    lines = [f"- {plain_text(club.name)}（{plain_text(club.category)}）" for club in clubs]
    shown = lines[:DIRECTORY_LIMIT]
    text = f"共 {len(clubs)} 个社团，只列名称和分类：\n" + "\n".join(shown)
    if len(lines) > len(shown):
        text += f"\n……另有 {len(lines) - len(shown)} 个社团未列出"
    return Source("club_list", DIRECTORY_ID, DIRECTORY_TITLE, text)


def _activity_phase(item: Activity, now: datetime) -> str:
    """以结束时间为准：状态字段由后台任务延迟更新，不能据此判断是否已结束。"""
    if item.end_time <= now:
        return "已结束"
    return "进行中" if item.start_time <= now else "未开始"


def _activity_source(db: Session, item: Activity, club_name: str, now: datetime) -> Source:
    text = (
        f"主办社团：{club_name}；类型：{plain_text(item.type)}；"
        f"地点：{plain_text(item.location)}；"
        f"时间：{beijing(item.start_time)} 至 {beijing(item.end_time)}（北京时间）；"
        f"状态：{_activity_phase(item, now)}；名额：{item.capacity}，"
        f"已报名：{registration_count(db, item.id)}\n"
        f"简介：{clip(plain_text(item.description), ACTIVITY_DESCRIPTION_CHARS)}"
    )
    return Source("activity", item.id, plain_text(item.title), text, item.club_id)


def public_source(
    db: Session,
    kind: Literal["club", "activity"],
    source_id: str,
    club_id: str | None,
    now: datetime,
) -> Source | None:
    """为显式来源取一条匿名可见的记录，按对话的社团范围限制。"""
    if kind == "club":
        if club_id and club_id != source_id:
            return None
        club = db.get(Club, source_id)
        return _club_source(db, club) if club else None

    query = (
        select(Activity, Club.name)
        .join(Club, Club.id == Activity.club_id)
        .where(public_activity_filter(), Activity.id == source_id)
    )
    if club_id:
        query = query.where(Activity.club_id == club_id)
    row = db.execute(query).one_or_none()
    return _activity_source(db, row[0], row[1], now) if row else None


def collect(db: Session, question: str, club_id: str | None, now: datetime) -> list[Source]:
    """按确定性的关键词规则取出与问题相关的平台数据；没有触发任何规则时返回空列表。

    club_id 只缩小范围。同一规则下，任何用户得到的结果相同。
    """
    clubs = list(db.scalars(select(Club).order_by(Club.created_at, Club.id)))
    names = {club.id: club.name for club in clubs}
    scope = [club for club in clubs if club.id == club_id] if club_id else clubs

    by_name = [club for club in scope if club.name in question]
    by_tag = [
        club
        for club in scope
        if club not in by_name
        and any(len(tag) >= MIN_TAG_CHARS and tag in question for tag in club.tags)
    ]
    by_category = [
        club for club in scope if club not in by_name + by_tag and club.category in question
    ]
    mentioned = by_name + by_tag + by_category
    club_hits = mentioned or (scope if _contains(question, CLUB_WORDS) else [])
    # 问题点名了社团（或限定了 clubId）时，活动、公告、招新也只取这些社团的
    focus = [club.id for club in mentioned] or ([club_id] if club_id else [])

    # 网站使用说明排在最前：命中了具体小节的问题，其余来源超出总字数时先被丢弃；不受 clubId 影响
    sources = [
        Source("guide", section.id, section.title, clip(section.body, GUIDE_CHARS))
        for section in match(question)
    ]
    # 名单紧跟说明之后、详细介绍之前：总字数超限时先丢后面的详细介绍，名单尽量保住
    if len(club_hits) > CLUB_LIMIT:
        sources.append(_directory_source(club_hits))
    sources += [_club_source(db, club) for club in club_hits[:CLUB_LIMIT]]

    public_activities = select(Activity).where(public_activity_filter())
    if club_id:
        public_activities = public_activities.where(Activity.club_id == club_id)
    titles = db.execute(public_activities.with_only_columns(Activity.id, Activity.title)).all()
    by_title = [row.id for row in titles if row.title and row.title in question]
    if by_title or _contains(question, ACTIVITY_WORDS):
        query = public_activities
        if focus and not club_id:
            query = query.where(Activity.club_id.in_(focus))
        if _contains(question, PAST_WORDS):
            query = query.where(Activity.end_time <= now).order_by(
                Activity.end_time.desc(), Activity.id
            )
        else:
            query = query.where(Activity.end_time > now).order_by(Activity.start_time, Activity.id)
        titled = []
        if by_title:
            titled = list(db.scalars(public_activities.where(Activity.id.in_(by_title))))
        found = {item.id: item for item in titled}
        # 只因标题命中而触发时，只带这几个活动，不再附带其他近期活动
        if _contains(question, ACTIVITY_WORDS):
            for item in db.scalars(query.limit(ACTIVITY_LIMIT)):
                found.setdefault(item.id, item)
        sources += [
            _activity_source(db, item, names.get(item.club_id, ""), now)
            for item in list(found.values())[:ACTIVITY_LIMIT]
        ]

    if _contains(question, NOTICE_WORDS):
        query = select(Notice).order_by(Notice.created_at.desc(), Notice.id)
        if focus:
            query = query.where(Notice.club_id.in_(focus))
        for item in db.scalars(query.limit(NOTICE_LIMIT)):
            text = (
                f"社团：{names.get(item.club_id, '')}；发布时间：{beijing(item.created_at)}\n"
                f"{clip(plain_text(item.content), NOTICE_CHARS)}"
            )
            sources.append(Source("notice", item.id, plain_text(item.title), text, item.club_id))

    if _contains(question, RECRUITMENT_WORDS):
        query = select(Recruitment).order_by(Recruitment.created_at.desc(), Recruitment.id)
        if focus:
            query = query.where(Recruitment.club_id.in_(focus))
        for item in db.scalars(query.limit(RECRUITMENT_LIMIT)):
            text = (
                f"社团：{names.get(item.club_id, '')}；截止日期：{item.deadline.isoformat()}\n"
                f"{clip(plain_text(item.content), RECRUITMENT_CHARS)}"
            )
            sources.append(
                Source("recruitment", item.id, plain_text(item.title), text, item.club_id)
            )

    kept, total = [], 0
    for source in sources:
        total += len(source.title) + len(source.text)
        if total > TOTAL_CHARS:
            break
        kept.append(source)
    return kept


def visible_refs(db: Session, refs: Iterable[dict]) -> set[tuple[str, str]]:
    """历史回答引用过的平台来源中，现在仍然存在且匿名可见的 (类型, id)。

    用于对话历史的失效判断：来源已删除、已下架或所属社团不存在时，不能再送回模型。
    无法识别的类型一律视为失效。
    """
    wanted: dict[str, set[str]] = {}
    for ref in refs:
        if "docId" not in ref:
            wanted.setdefault(ref.get("type", ""), set()).add(ref.get("id", ""))
    alive: set[tuple[str, str]] = {
        ("guide", item) for item in wanted.get("guide", set()) & SECTION_IDS
    }
    # 社团名单由公开的社团数据生成，始终存在
    if DIRECTORY_ID in wanted.get("club_list", set()):
        alive.add(("club_list", DIRECTORY_ID))

    def keep(kind: str, ids: Iterable[str]) -> None:
        alive.update((kind, item) for item in ids)

    if wanted.get("club"):
        keep("club", db.scalars(select(Club.id).where(Club.id.in_(wanted["club"]))))
    if wanted.get("activity"):
        keep(
            "activity",
            db.scalars(
                select(Activity.id).where(
                    public_activity_filter(), Activity.id.in_(wanted["activity"])
                )
            ),
        )
    if wanted.get("notice"):
        keep(
            "notice",
            db.scalars(
                select(Notice.id)
                .join(Club, Club.id == Notice.club_id)
                .where(Notice.id.in_(wanted["notice"]))
            ),
        )
    if wanted.get("recruitment"):
        keep(
            "recruitment",
            db.scalars(
                select(Recruitment.id)
                .join(Club, Club.id == Recruitment.club_id)
                .where(Recruitment.id.in_(wanted["recruitment"]))
            ),
        )
    return alive


def compare_public_clubs(
    db: Session, club_ids: list[str], days: int, fields: list[str], now: datetime
):
    """按用户选中顺序返回公开依据，不将社团资料或用户历史送入模型。"""
    clubs = {c.id: c for c in db.scalars(select(Club).where(Club.id.in_(club_ids)))}
    rows = []
    for ident in club_ids:
        club = clubs.get(ident)
        if club is None:
            fail(1404, "所选社团已不存在，请重新选择")
        row = {"id": ident, "name": club.name}
        if "profile" in fields:
            row["profile"] = plain_text(club.description)
        if "activities" in fields:
            query = select(Activity).where(
                Activity.club_id == ident,
                upcoming_activity_filter(now),
                Activity.start_time < now + timedelta(days=days),
            )
            row["activityCount"] = db.scalar(select(func.count()).select_from(query.subquery()))
            row["activities"] = [
                {"id": a.id, "title": a.title, "startTime": iso(a.start_time)}
                for a in db.scalars(query.order_by(Activity.start_time, Activity.id).limit(3))
            ]
        if "recruitment" in fields:
            post = db.scalar(
                select(Recruitment)
                .where(
                    Recruitment.club_id == ident,
                    Recruitment.deadline >= now.replace(tzinfo=UTC).astimezone(BEIJING).date(),
                )
                .order_by(Recruitment.created_at.desc(), Recruitment.id)
                .limit(1)
            )
            row["recruitment"] = (
                {
                    "title": post.title,
                    "content": plain_text(post.content),
                    "deadline": post.deadline.isoformat(),
                }
                if post
                else None
            )
        rows.append(row)
    return rows
