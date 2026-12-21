from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common import iso, plain_text
from app.models import (
    Activity,
    AiAuditLog,
    AiConversation,
    AiMessage,
    Application,
    Club,
    KbDocument,
    Member,
    Notification,
    Registration,
    User,
    Venue,
    VenueReservation,
)


def user_data(db: Session, user: User) -> dict:
    club = db.get(Club, user.club_id) if user.club_id else None
    return {
        "id": user.id,
        "name": user.name,
        "studentNo": user.student_no,
        "email": user.email,
        "role": user.role,
        "avatar": user.avatar,
        "clubId": user.club_id,
        "clubName": club.name if club else None,
    }


def club_data(db: Session, club: Club, *, member_count: int | None = None) -> dict:
    if member_count is None:
        member_count = db.scalar(
            select(func.count()).select_from(Member).where(Member.club_id == club.id)
        )
    return {
        "id": club.id,
        "name": club.name,
        "category": club.category,
        "logo": club.logo,
        "cover": club.cover,
        # 历史数据可能残留 <p> 等标签，读取时统一归一为纯文本
        "description": plain_text(club.description),
        "introduction": plain_text(club.introduction),
        "foundedAt": club.founded_at.isoformat(),
        "tags": club.tags,
        "memberCount": member_count,
    }


def clubs_data(db: Session, clubs: list[Club]) -> list[dict]:
    if not clubs:
        return []
    counts = dict(
        db.execute(
            select(Member.club_id, func.count())
            .where(Member.club_id.in_([club.id for club in clubs]))
            .group_by(Member.club_id)
        ).all()
    )
    return [club_data(db, club, member_count=counts.get(club.id, 0)) for club in clubs]


def club_relation(db: Session, club_id: str, user: User) -> str:
    """当前用户与社团的关系：member / pending / approved / rejected / none。

    详情页据此提示「你已提交申请」「你已是成员」，避免学生提交后看不到进度。
    """
    if db.scalar(select(Member.id).where(Member.club_id == club_id, Member.user_id == user.id)):
        return "member"
    latest = db.scalar(
        select(Application.status)
        .where(Application.club_id == club_id, Application.user_id == user.id)
        .order_by(Application.created_at.desc(), Application.id.desc())
        .limit(1)
    )
    return latest or "none"


def application_data(db: Session, item: Application) -> dict:
    return {
        "id": item.id,
        "clubId": item.club_id,
        "clubName": db.get(Club, item.club_id).name,
        "applicantName": db.get(User, item.user_id).name,
        "message": item.message,
        "status": item.status,
        "createdAt": iso(item.created_at),
        "reviewedAt": iso(item.reviewed_at),
    }


def member_data(db: Session, member: Member) -> dict:
    return {
        "id": member.id,
        "name": db.get(User, member.user_id).name,
        "role": member.role,
        "joinedAt": iso(member.created_at),
    }


def registration_count(db: Session, activity_id: str) -> int:
    return db.scalar(
        select(func.count())
        .select_from(Registration)
        .where(Registration.activity_id == activity_id, Registration.status == "registered")
    )


def activity_data(
    db: Session,
    activity: Activity,
    user: User | None = None,
    *,
    club_name: str | None = None,
    registered_count: int | None = None,
    registered: bool | None = None,
) -> dict:
    if registered is None:
        registered = bool(
            user
            and db.scalar(
                select(Registration.id).where(
                    Registration.activity_id == activity.id,
                    Registration.user_id == user.id,
                    Registration.status == "registered",
                )
            )
        )
    if registered_count is None:
        registered_count = registration_count(db, activity.id)
    if club_name is None:
        club_name = db.get(Club, activity.club_id).name
    return {
        "id": activity.id,
        "clubId": activity.club_id,
        "clubName": club_name,
        "title": activity.title,
        "cover": activity.cover,
        "description": activity.description,
        "location": activity.location,
        "startTime": iso(activity.start_time),
        "endTime": iso(activity.end_time),
        "status": activity.status,
        "capacity": activity.capacity,
        "registeredCount": registered_count,
        "type": activity.type,
        "registered": registered,
    }


def activities_data(
    db: Session, activities: list[Activity], user: User | None = None
) -> list[dict]:
    if not activities:
        return []
    ids = [item.id for item in activities]
    counts = dict(
        db.execute(
            select(Registration.activity_id, func.count())
            .where(Registration.activity_id.in_(ids), Registration.status == "registered")
            .group_by(Registration.activity_id)
        ).all()
    )
    club_names = dict(
        db.execute(
            select(Club.id, Club.name).where(Club.id.in_({item.club_id for item in activities}))
        ).all()
    )
    registered_ids = set()
    if user:
        registered_ids = set(
            db.scalars(
                select(Registration.activity_id).where(
                    Registration.activity_id.in_(ids),
                    Registration.user_id == user.id,
                    Registration.status == "registered",
                )
            ).all()
        )
    return [
        activity_data(
            db,
            item,
            user,
            club_name=club_names[item.club_id],
            registered_count=counts.get(item.id, 0),
            registered=item.id in registered_ids,
        )
        for item in activities
    ]


def registration_data(db: Session, item: Registration) -> dict:
    return {
        "id": item.id,
        "activityId": item.activity_id,
        "userId": item.user_id,
        "userName": db.get(User, item.user_id).name,
        "status": item.status,
        "createdAt": iso(item.created_at),
    }


def notification_data(item: Notification) -> dict:
    return {
        "id": item.id,
        "type": item.type,
        "title": item.title,
        "content": item.content,
        "read": item.read,
        "createdAt": iso(item.created_at),
        "link": item.link,
    }


def venue_data(venue: Venue, days: list[date], taken: set[tuple[str, str]]) -> dict:
    """场地与可预约时段；taken 为已被待审/已通过预约占用的 (日期, 时段) 集合。"""
    return {
        "id": venue.id,
        "name": venue.name,
        "location": venue.location,
        "slots": [
            {
                "date": day.isoformat(),
                "timeSlot": slot,
                "available": (day.isoformat(), slot) not in taken,
            }
            for day in days
            for slot in venue.time_slots
        ],
    }


def venue_reservation_data(db: Session, item: VenueReservation) -> dict:
    venue = db.get(Venue, item.venue_id)
    club = db.get(Club, item.club_id)
    return {
        "id": item.id,
        "venueId": item.venue_id,
        "venueName": venue.name if venue else "",
        "clubId": item.club_id,
        "clubName": club.name if club else "",
        "date": item.reserve_date.isoformat(),
        "timeSlot": item.time_slot,
        "purpose": item.purpose,
        "items": item.items,
        "status": item.status,
        "comment": item.comment,
        "reviewedAt": iso(item.reviewed_at),
        "createdAt": iso(item.created_at),
    }


def kb_document_data(db: Session, document: KbDocument) -> dict:
    """只含元数据，不含正文或片段。"""
    return {
        "id": document.id,
        "clubId": document.club_id,
        "clubName": db.get(Club, document.club_id).name,
        "title": document.title,
        "size": document.size,
        "visibility": document.visibility,
        "uploadedBy": db.get(User, document.uploaded_by).name,
        "uploadedAt": iso(document.created_at),
    }


def conversation_data(item: AiConversation) -> dict:
    return {
        "id": item.id,
        "title": item.title,
        "clubId": item.club_id,
        "createdAt": iso(item.created_at),
        "updatedAt": iso(item.updated_at),
    }


def public_references(stored: list[dict]) -> list[dict]:
    """入库的引用含当时送入模型的全部来源；对外只给被引用的，并带来源类型。

    旧记录没有 cited 字段，视为引用；没有 type 的视为知识库文档。
    文档额外保留 docId（与 id 相同），平台来源在有所属社团时带 clubId。
    """
    result = []
    for ref in stored:
        if not ref.get("cited", True):
            continue
        kind = ref.get("type", "document")
        if kind == "document":
            result.append(
                {
                    "type": kind,
                    "id": ref["docId"],
                    "docId": ref["docId"],
                    "title": ref["title"],
                    **({"chunkIndex": ref["chunkIndex"]} if "chunkIndex" in ref else {}),
                }
            )
            continue
        item = {"type": kind, "id": ref["id"], "title": ref["title"]}
        if ref.get("clubId"):
            item["clubId"] = ref["clubId"]
        result.append(item)
    return result


def message_data(item: AiMessage) -> dict:
    return {
        "id": item.id,
        "role": item.role,
        "content": item.content,
        "references": public_references(item.refs),
        "createdAt": iso(item.created_at),
    }


def audit_data(item: AiAuditLog) -> dict:
    return {
        "id": item.id,
        "userId": item.user_id,
        "clubId": item.club_id,
        "conversationId": item.conversation_id,
        "action": item.action,
        "status": item.status,
        "errorCode": item.error_code,
        "hitCount": item.hit_count,
        "refDocIds": item.ref_doc_ids,
        "questionLength": item.question_length,
        "model": item.model,
        "latencyMs": item.latency_ms,
        "promptTokens": item.prompt_tokens,
        "completionTokens": item.completion_tokens,
        "createdAt": iso(item.created_at),
    }
