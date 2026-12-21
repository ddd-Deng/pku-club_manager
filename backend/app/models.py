from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME, VARCHAR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.common import new_id, utcnow


class Base(DeclarativeBase):
    pass


class Record:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Club(Record, Base):
    __tablename__ = "clubs"
    name: Mapped[str] = mapped_column(String(100), unique=True)
    category: Mapped[str] = mapped_column(String(30), index=True)
    logo: Mapped[str] = mapped_column(String(2048), default="🎓")
    cover: Mapped[str] = mapped_column(String(2048), default="")
    description: Mapped[str] = mapped_column(String(500), default="")
    introduction: Mapped[str] = mapped_column(Text, default="")
    founded_at: Mapped[date]
    tags: Mapped[list] = mapped_column(JSON, default=list)


class User(Record, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('student','clubAdmin','admin')"),
        CheckConstraint(
            "(role = 'clubAdmin' AND club_id IS NOT NULL) OR "
            "(role IN ('student','admin') AND club_id IS NULL)",
            name="ck_users_role_club",
        ),
        UniqueConstraint("club_id", name="uq_users_managed_club"),
        Index("ix_users_club_id", "club_id"),
    )
    name: Mapped[str] = mapped_column(String(100))
    student_no: Mapped[str] = mapped_column(String(32), unique=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="student")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    avatar: Mapped[str] = mapped_column(String(2048), default="🧑‍🎓")
    club_id: Mapped[str | None] = mapped_column(ForeignKey("clubs.id"))


class StudentIdentity(Base):
    __tablename__ = "student_identities"
    student_no: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(254), unique=True)


class LoginSession(Record, Base):
    __tablename__ = "login_sessions"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class Member(Record, Base):
    __tablename__ = "members"
    __table_args__ = (
        UniqueConstraint("club_id", "user_id", name="uq_member_club_user"),
        CheckConstraint("role IN ('member','officer','owner')"),
    )
    club_id: Mapped[str] = mapped_column(ForeignKey("clubs.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="member")


class Notice(Record, Base):
    __tablename__ = "notices"
    club_id: Mapped[str] = mapped_column(ForeignKey("clubs.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)


class Recruitment(Record, Base):
    __tablename__ = "recruitments"
    club_id: Mapped[str] = mapped_column(ForeignKey("clubs.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    deadline: Mapped[date]


class Application(Record, Base):
    __tablename__ = "applications"
    __table_args__ = (
        Index("ix_application_club_user_status", "club_id", "user_id", "status"),
        CheckConstraint("status IN ('pending','approved','rejected')"),
    )
    club_id: Mapped[str] = mapped_column(ForeignKey("clubs.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    message: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    comment: Mapped[str | None] = mapped_column(String(500))


class Activity(Record, Base):
    __tablename__ = "activities"
    __table_args__ = (
        CheckConstraint("capacity > 0"),
        CheckConstraint("end_time > start_time"),
        CheckConstraint("status IN ('draft','published','unpublished','finished')"),
    )
    club_id: Mapped[str] = mapped_column(ForeignKey("clubs.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    cover: Mapped[str] = mapped_column(String(2048), default="🎯")
    location: Mapped[str] = mapped_column(String(200))
    start_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    end_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    capacity: Mapped[int]
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    type: Mapped[str] = mapped_column(String(30))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime)


class ActivityView(Base):
    __tablename__ = "activity_views"
    __table_args__ = (
        UniqueConstraint("activity_id", "user_id", "view_date", name="uq_activity_view_day"),
        Index("ix_activity_views_time_activity", "viewed_at", "activity_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    activity_id: Mapped[str] = mapped_column(ForeignKey("activities.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    view_date: Mapped[date] = mapped_column(Date)
    viewed_at: Mapped[datetime] = mapped_column(DateTime().with_variant(DATETIME(fsp=6), "mysql"))
    searched_at: Mapped[datetime | None] = mapped_column(
        DateTime().with_variant(DATETIME(fsp=6), "mysql")
    )


class Registration(Record, Base):
    __tablename__ = "registrations"
    __table_args__ = (
        UniqueConstraint("activity_id", "user_id", name="uq_registration_activity_user"),
        CheckConstraint("status IN ('registered','cancelled')"),
    )
    activity_id: Mapped[str] = mapped_column(ForeignKey("activities.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="registered")
    created_at: Mapped[datetime] = mapped_column(
        DateTime().with_variant(DATETIME(fsp=6), "mysql"), default=utcnow
    )


class Notification(Record, Base):
    __tablename__ = "notifications"
    __table_args__ = (CheckConstraint("type IN ('application','activity','venue')"),)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    type: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    read: Mapped[bool] = mapped_column(default=False)
    link: Mapped[str] = mapped_column(String(300))


class SearchHistory(Base):
    __tablename__ = "search_history"
    __table_args__ = (
        UniqueConstraint("user_id", "keyword", name="uq_search_history_user_keyword"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    keyword: Mapped[str] = mapped_column(
        String(200).with_variant(VARCHAR(200, collation="utf8mb4_bin"), "mysql")
    )
    searched_at: Mapped[datetime] = mapped_column(
        DateTime().with_variant(DATETIME(fsp=6), "mysql"), default=utcnow
    )


class Venue(Record, Base):
    __tablename__ = "venues"
    name: Mapped[str] = mapped_column(String(100), unique=True)
    location: Mapped[str] = mapped_column(String(200))
    # 每日可预约的时段模板，例如 ["14:00-16:00", "19:00-21:00"]
    time_slots: Mapped[list] = mapped_column(JSON, default=list)


class VenueReservation(Record, Base):
    __tablename__ = "venue_reservations"
    __table_args__ = (
        Index("ix_reservation_venue_date_slot", "venue_id", "reserve_date", "time_slot"),
        CheckConstraint("status IN ('pending','approved','rejected')"),
    )
    venue_id: Mapped[str] = mapped_column(ForeignKey("venues.id"), index=True)
    club_id: Mapped[str] = mapped_column(ForeignKey("clubs.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    reserve_date: Mapped[date] = mapped_column(Date)
    time_slot: Mapped[str] = mapped_column(String(20))
    purpose: Mapped[str] = mapped_column(String(200))
    items: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    comment: Mapped[str | None] = mapped_column(String(500))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)


class KbDocument(Record, Base):
    __tablename__ = "kb_documents"
    __table_args__ = (
        CheckConstraint(
            "visibility IN ('public','member','officer','manager')",
            name="ck_kb_documents_visibility",
        ),
    )
    club_id: Mapped[str] = mapped_column(ForeignKey("clubs.id"), index=True)
    title: Mapped[str] = mapped_column(String(255))
    filename: Mapped[str] = mapped_column(String(255))
    size: Mapped[int]
    visibility: Mapped[str] = mapped_column(String(20))
    uploaded_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime)


class KbChunk(Record, Base):
    """文档的文本片段；club_id 与 visibility 从所属文档复制，供检索时直接过滤。"""

    __tablename__ = "kb_chunks"
    __table_args__ = (
        CheckConstraint(
            "visibility IN ('public','member','officer','manager')",
            name="ck_kb_chunks_visibility",
        ),
        Index(
            "ft_kb_chunks_content", "content", mysql_prefix="FULLTEXT", mysql_with_parser="ngram"
        ),
    )
    document_id: Mapped[str] = mapped_column(ForeignKey("kb_documents.id"), index=True)
    club_id: Mapped[str] = mapped_column(ForeignKey("clubs.id"), index=True)
    visibility: Mapped[str] = mapped_column(String(20))
    chunk_index: Mapped[int]
    content: Mapped[str] = mapped_column(Text)


class AiConversation(Record, Base):
    __tablename__ = "ai_conversations"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    club_id: Mapped[str | None] = mapped_column(ForeignKey("clubs.id"))
    title: Mapped[str] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AiMessage(Record, Base):
    __tablename__ = "ai_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user','assistant')", name="ck_ai_messages_role"),
        UniqueConstraint("conversation_id", "seq", name="uq_ai_messages_conversation_seq"),
    )
    conversation_id: Mapped[str] = mapped_column(ForeignKey("ai_conversations.id"), index=True)
    # 对话内递增序号：同一秒写入的消息也能稳定排序
    seq: Mapped[int]
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    refs: Mapped[list] = mapped_column("references", JSON, default=list)


class AiDailyUsage(Base):
    __tablename__ = "ai_daily_usage"
    __table_args__ = (CheckConstraint("used_count >= 0", name="ck_ai_daily_usage_used_count"),)

    usage_date: Mapped[date] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)
    used_count: Mapped[int] = mapped_column(default=0, server_default="0")


class AiAuditLog(Record, Base):
    """AI 调用审计：只追加，只存 id、数字和枚举值。"""

    __tablename__ = "ai_audit_logs"
    __table_args__ = (
        CheckConstraint(
            "action IN ('chat','search','kb_upload','kb_delete','conversation_delete')",
            name="ck_ai_audit_logs_action",
        ),
        CheckConstraint(
            "status IN ('ok','no_hit','denied','error')", name="ck_ai_audit_logs_status"
        ),
        Index("ix_ai_audit_logs_created_at", "created_at"),
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    # 不建外键：被审计的社团或对话删除后，记录仍需保留
    club_id: Mapped[str | None] = mapped_column(String(36), index=True)
    conversation_id: Mapped[str | None] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(10))
    error_code: Mapped[int | None]
    hit_count: Mapped[int] = mapped_column(default=0)
    ref_doc_ids: Mapped[list] = mapped_column(JSON, default=list)
    question_length: Mapped[int] = mapped_column(default=0)
    model: Mapped[str | None] = mapped_column(String(100))
    latency_ms: Mapped[int] = mapped_column(default=0)
    prompt_tokens: Mapped[int | None]
    completion_tokens: Mapped[int | None]


# Explicit MySQL options for all tables, including migration-created tables.
for table in Base.metadata.tables.values():
    table.dialect_options["mysql"]["engine"] = "InnoDB"
    table.dialect_options["mysql"]["charset"] = "utf8mb4"
