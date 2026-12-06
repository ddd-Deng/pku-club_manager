"""活动可见性的既有行为（草稿与已下架、已删除、已结束、近期列表）。

这些断言在抽取共享过滤函数之前就已存在于路由中；重构不得改变其中任何一条。
账号与活动均为假数据。
"""

from datetime import timedelta

import pytest

from app.common import utcnow
from app.models import Activity, User
from app.security import passwords
from tests.conftest import headers

pytestmark = pytest.mark.mysql


def add_activity(sessions, activity_id, club_id="c-1", status="published", **fields):
    now = utcnow()
    values = {
        "id": activity_id,
        "club_id": club_id,
        "title": f"标题-{activity_id}",
        "description": "假描述",
        "location": "假地点",
        "start_time": now + timedelta(days=3),
        "end_time": now + timedelta(days=3, hours=2),
        "capacity": 10,
        "status": status,
        "type": "实践",
        **fields,
    }
    with sessions.begin() as db:
        db.add(Activity(**values))


@pytest.fixture
def activities(sessions):
    now = utcnow()
    add_activity(sessions, "t-pub")
    add_activity(sessions, "t-draft", status="draft")
    add_activity(sessions, "t-off", status="unpublished")
    add_activity(
        sessions,
        "t-fin",
        status="finished",
        start_time=now - timedelta(days=3),
        end_time=now - timedelta(days=3) + timedelta(hours=2),
    )
    # 已过结束时间但后台任务尚未把状态置为 finished
    add_activity(
        sessions,
        "t-stale",
        start_time=now - timedelta(days=2),
        end_time=now - timedelta(days=2) + timedelta(hours=2),
    )
    add_activity(sessions, "t-deleted", status="draft", deleted_at=now)
    add_activity(sessions, "t-c2-draft", club_id="c-2", status="draft")
    add_activity(sessions, "t-c2-pub", club_id="c-2")


@pytest.fixture
def other_owner(client, sessions):
    """c-2 的社长，用于验证不能越过本社团。"""
    with sessions.begin() as db:
        db.add(
            User(
                id="u-club2",
                name="假社长",
                student_no="2021003",
                email="club2@example.test",
                role="clubAdmin",
                club_id="c-2",
                password_hash=passwords.hash("123456"),
            )
        )
    body = client.post("/api/auth/login", json={"account": "2021003", "password": "123456"})
    return headers(body.json()["data"]["token"])


def ids(response):
    body = response.json()
    assert response.status_code == 200 and body["code"] == 0, body
    data = body["data"]
    found = {item["id"] for item in (data["list"] if isinstance(data, dict) else data)}
    return {item for item in found if item.startswith("t-")}  # 忽略演示种子里的活动


def test_default_list_hides_draft_and_unpublished_from_everyone(client, tokens, activities):
    expected = {"t-pub", "t-fin", "t-stale", "t-c2-pub"}
    assert ids(client.get("/api/activities", params={"pageSize": 100})) == expected
    for role in ("student", "owner", "admin"):
        response = client.get(
            "/api/activities", params={"pageSize": 100}, headers=headers(tokens[role])
        )
        assert ids(response) == expected


def test_draft_and_unpublished_lists_require_manager(client, tokens, activities):
    for status in ("draft", "unpublished"):
        params = {"status": status, "pageSize": 100}
        assert client.get("/api/activities", params=params).status_code == 401
        student = client.get("/api/activities", params=params, headers=headers(tokens["student"]))
        assert student.status_code == 403


def test_owner_sees_only_own_club_drafts_and_admin_sees_all(client, tokens, activities):
    params = {"status": "draft", "pageSize": 100}
    owner = client.get("/api/activities", params=params, headers=headers(tokens["owner"]))
    assert ids(owner) == {"t-draft"}
    admin = client.get("/api/activities", params=params, headers=headers(tokens["admin"]))
    assert ids(admin) == {"t-draft", "t-c2-draft"}
    off = client.get(
        "/api/activities",
        params={"status": "unpublished", "pageSize": 100},
        headers=headers(tokens["owner"]),
    )
    assert ids(off) == {"t-off"}


def test_owner_cannot_list_another_clubs_drafts(client, tokens, activities):
    response = client.get(
        "/api/activities",
        params={"status": "draft", "clubId": "c-2"},
        headers=headers(tokens["owner"]),
    )
    assert response.status_code == 403 and response.json()["code"] == 403


def test_draft_detail_visibility(client, tokens, activities, other_owner):
    for activity_id in ("t-draft", "t-off"):
        path = f"/api/activities/{activity_id}"
        assert client.get(path).status_code == 401
        assert client.get(path, headers=headers(tokens["student"])).status_code == 403
        assert client.get(path, headers=other_owner).status_code == 403
        assert client.get(path, headers=headers(tokens["owner"])).json()["code"] == 0
        assert client.get(path, headers=headers(tokens["admin"])).json()["code"] == 0


def test_published_and_finished_detail_is_anonymous(client, activities):
    for activity_id in ("t-pub", "t-fin", "t-stale"):
        assert client.get(f"/api/activities/{activity_id}").json()["code"] == 0


def test_deleted_activity_is_not_found_for_everyone(client, tokens, activities):
    for token in (None, tokens["student"], tokens["owner"], tokens["admin"]):
        response = client.get(
            "/api/activities/t-deleted", headers=headers(token) if token else None
        )
        assert response.status_code == 200 and response.json()["code"] == 1404


def test_upcoming_only_lists_future_published(client, activities):
    # 未来的已发布活动；草稿、已下架、已结束、已过期（状态未置 finished）都不出现
    assert ids(client.get("/api/activities/upcoming", params={"limit": 100})) == {
        "t-pub",
        "t-c2-pub",
    }


def test_club_detail_recent_activities_are_published_only(client, activities):
    detail = client.get("/api/clubs/c-1").json()["data"]
    shown = {item["id"] for item in detail["recentActivities"]}
    assert not shown & {"t-draft", "t-off", "t-deleted", "t-fin"}
