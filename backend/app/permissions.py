"""知识库的可检索范围。所有读取知识库内容的地方都必须经由本模块过滤。"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from sqlalchemy import ColumnElement, and_, exists, or_, select, true
from sqlalchemy.orm import Session, aliased

from app.common import fail
from app.models import Club, KbChunk, KbDocument, Member, User

# 级别逐级包含：能看高级别者也能看全部更低级别
LEVELS = {"public": 1, "member": 2, "officer": 3, "manager": 4}
PUBLIC_LEVEL = LEVELS["public"]
MEMBER_ROLE_LEVELS = {
    "member": LEVELS["member"],
    "officer": LEVELS["officer"],
    "owner": LEVELS["manager"],
}


@dataclass(frozen=True)
class Scope:
    """用户的可检索范围：未列出的社团一律只有 public。"""

    club_levels: Mapping[str, int] = field(default_factory=dict)

    def level(self, club_id: str) -> int:
        return self.club_levels.get(club_id, PUBLIC_LEVEL)


def allowed_scope(db: Session, user: User) -> Scope:
    """按当前数据库记录计算范围。系统管理员在此没有任何额外权限。

    Member 没有状态字段：退出或移除会删除记录，未通过的申请不会生成记录。
    若以后增加成员状态，这里必须只统计有效成员。
    """
    levels: dict[str, int] = {}
    for club_id, role in db.execute(
        select(Member.club_id, Member.role).where(Member.user_id == user.id)
    ):
        level = MEMBER_ROLE_LEVELS.get(role, PUBLIC_LEVEL)
        levels[club_id] = max(level, levels.get(club_id, PUBLIC_LEVEL))
    if user.role == "clubAdmin" and user.club_id:
        levels[user.club_id] = LEVELS["manager"]
    return Scope(levels)


def _visibility_filter(
    scope: Scope, club_id: str | None, model: type[KbChunk] | type[KbDocument]
) -> ColumnElement[bool]:
    conditions = [model.visibility == "public"]
    for owned_id, level in sorted(scope.club_levels.items()):
        if level > PUBLIC_LEVEL:
            visible = [name for name, value in LEVELS.items() if value <= level]
            conditions.append(and_(model.club_id == owned_id, model.visibility.in_(visible)))
    allowed = or_(*conditions)
    return and_(model.club_id == club_id, allowed) if club_id else allowed


def chunk_filter(scope: Scope, club_id: str | None = None) -> ColumnElement[bool]:
    """片段检索的 SQL WHERE 条件。club_id 只缩小范围，不会提升级别。

    条件关联 KbDocument 并要求 deleted_at 为空，已软删除文档的残留片段不会被检索到。
    注意：片段上的 visibility（以及 club_id）是入库时从文档复制的，过滤以片段上的值为准。
    日后如增加修改文档可见级别的接口，必须在同一事务内同步更新其全部片段。
    """
    # 使用别名：外层查询即使也关联了 KbDocument，子查询仍独立成立
    owner = aliased(KbDocument)
    live_document = exists().where(owner.id == KbChunk.document_id, owner.deleted_at.is_(None))
    return and_(_visibility_filter(scope, club_id, KbChunk), live_document)


def document_filter(scope: Scope, club_id: str | None = None) -> ColumnElement[bool]:
    """按调用者本人级别过滤未删除的文档；检索与历史引用校验使用，admin 无例外。"""
    return and_(KbDocument.deleted_at.is_(None), _visibility_filter(scope, club_id, KbDocument))


def document_list_filter(
    user: User, scope: Scope, club_id: str | None = None
) -> ColumnElement[bool]:
    """文档元数据列表的条件。仅此处允许 admin 看到全部社团；不得用于读取正文或片段。"""
    if user.role != "admin":
        return document_filter(scope, club_id)
    visible = KbDocument.club_id == club_id if club_id else true()
    return and_(KbDocument.deleted_at.is_(None), visible)


def require_club(db: Session, club_id: str) -> Club:
    """请求指定的社团必须存在；存在即可用于缩小范围。"""
    club = db.get(Club, club_id)
    if club is None:
        fail(1404, "社团不存在")
    return club
