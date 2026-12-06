"""活动的可见性条件：活动接口与（以后的）AI 问答共用，不得另写更宽松的规则。

- 已发布和已结束的活动对所有人可见（包含未登录）；
- 草稿和已下架只有管理者可见，由路由按角色判断，本模块只提供状态集合；
- 已软删除的活动对任何人都不存在。
"""

from datetime import datetime

from sqlalchemy import ColumnElement, and_

from app.models import Activity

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
