"""活动热度的计分、可见性、按日去重与滚动窗口。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.common import utcnow
from app.models import Activity, ActivityView, Registration
from app.routes import activities
from tests.conftest import headers

pytestmark = pytest.mark.mysql
RANKING = "/api/activities/trending"


def scores(client):
    result = client.get(RANKING, params={"limit": 100}).json()
    assert result["code"] == 0
    return {item["id"]: item["heatScore"] for item in result["data"]}


def test_daily_views_search_and_cancellation(client, tokens, sessions):
    url = "/api/activities/a-1"
    auth = headers(tokens["student"])
    assert client.post(url + "/view", json={}).status_code == 401
    assert client.get(url, headers=auth).json()["code"] == 0
    assert scores(client)["a-1"] == 0
    for search, expected in [(False, 1), (False, 1), (True, 3), (True, 3), (False, 3)]:
        body = client.post(url + "/view", headers=auth, json={"fromSearch": search}).json()
        assert body["code"] == 0
        assert scores(client)["a-1"] == expected
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(ActivityView)) == 1
    assert client.post(url + "/view", json={}, headers=headers(tokens["owner"])).json()["code"] == 0
    assert client.post(url + "/registrations", headers=auth).json()["code"] == 0
    assert scores(client)["a-1"] == 14
    club = client.get("/api/clubs/c-1").json()["data"]
    assert club["recentActivities"][0]["heatScore"] == 14
    assert client.delete(url + "/registrations", headers=auth).json()["code"] == 0
    assert scores(client)["a-1"] == 4


def test_exact_72_hours_and_independent_expiry(client, tokens, sessions, monkeypatch):
    # UTC 15:59:59 对应北京时间午夜前一秒，过午夜后同一账号可再记一次。
    now = utcnow().replace(microsecond=0)
    boundary = datetime.combine(now.date(), datetime.min.time()) + timedelta(hours=16)
    if boundary > now:
        boundary -= timedelta(days=1)
    first = boundary - timedelta(seconds=2)
    auth = headers(tokens["student"])
    url = "/api/activities/a-8"
    with sessions.begin() as db:
        db.add(Registration(activity_id="a-8", user_id="u-student", created_at=first))

    def set_time(when):
        monkeypatch.setattr(activities, "utcnow", lambda: when)

    for second in range(3):
        set_time(first + timedelta(seconds=second))
        result = client.post(url + "/view", headers=auth, json={"fromSearch": second == 0})
        assert result.json()["code"] == 0
    # 一条有效报名、两天的访问和一次搜索，三个时间点依次离开窗口。
    for second, expected in enumerate([14, 2, 1, 0]):
        set_time(first + timedelta(hours=72, seconds=second))
        assert scores(client)["a-8"] == expected
    assert client.get(url).json()["data"]["registeredCount"] == 1


def test_ranking_filters_before_limit(client, sessions, tokens):
    now = utcnow()
    with sessions.begin() as db:
        db.get(Activity, "a-1").status = "draft"
        db.get(Activity, "a-2").status = "unpublished"
        db.get(Activity, "a-3").deleted_at = now
        db.get(Activity, "a-4").start_time = now - timedelta(seconds=1)
        db.get(Activity, "a-5").status = "finished"
        db.get(Activity, "a-7").start_time = db.get(Activity, "a-6").start_time
    auth = headers(tokens["student"])
    for index in range(1, 6):
        result = client.post(f"/api/activities/a-{index}/view", headers=auth, json={})
        assert result.json()["code"] != 0
    assert client.post("/api/activities/a-8/view", headers=auth, json={}).json()["code"] == 0
    assert list(scores(client)) == ["a-8", "a-6", "a-7"]
    assert [row["id"] for row in client.get(RANKING + "?limit=1").json()["data"]] == ["a-8"]
    assert client.get(RANKING + "?limit=0").json()["code"] == 1003


def test_concurrent_search_and_ordinary_views_beyond_first_page(client, tokens, sessions):
    # 热门活动排在列表第 31 条之后，验证先在全部活动中计算热度，再取前五。
    now = utcnow()
    with sessions.begin() as db:
        for i in range(30):
            db.add(
                Activity(
                    id=f"later-{i}",
                    club_id="c-1",
                    title=f"活动 {i}",
                    description="测试",
                    location="校园",
                    capacity=10,
                    type="实践",
                    status="published",
                    start_time=now + timedelta(hours=1),
                    end_time=now + timedelta(hours=2),
                )
            )

    def visit(search):
        return client.post(
            "/api/activities/a-8/view",
            headers=headers(tokens["student"]),
            json={"fromSearch": search},
        ).json()["code"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(visit, [False, True, True, False])) == [0, 0, 0, 0]
    result = client.get(RANKING).json()["data"]
    assert len(result) == 5
    assert (result[0]["id"], result[0]["heatScore"]) == ("a-8", 3)
