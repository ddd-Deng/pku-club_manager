"""Public combined search and private, persistent search history."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from threading import Barrier

import pytest
from sqlalchemy import select

from app.models import Activity, Club, SearchHistory
from tests.conftest import headers

pytestmark = pytest.mark.mysql


def find(client, keyword, token=None, **params):
    return client.get(
        "/api/search",
        headers=headers(token) if token else {},
        params={"keyword": keyword, **params},
    )


def data(response):
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["code"] == 0, payload
    return payload["data"]


def activity(id, club_id, start, *, status="published", kind="讲座", deleted_at=None):
    return Activity(
        id=id,
        club_id=club_id,
        title=f"纸鹤项目 {id}",
        description="活动介绍",
        location="教室",
        start_time=start,
        end_time=start + timedelta(hours=1),
        capacity=20,
        status=status,
        type=kind,
        deleted_at=deleted_at,
    )


@pytest.fixture
def records(sessions):
    start = datetime(2025, 11, 30, 16)
    with sessions.begin() as db:
        db.add_all(
            [
                Club(
                    id="s-z",
                    name="纸鹤剧场社",
                    category="文化艺术",
                    description="社团简介",
                    founded_at=date(2020, 1, 1),
                ),
                Club(
                    id="s-a",
                    name="公益筹备社",
                    category="志愿服务",
                    description="<p>组织纸鹤项目</p>",
                    tags=["标签%_字面"],
                    founded_at=date(2020, 1, 1),
                ),
            ]
        )
        db.flush()
        db.add_all(
            [
                activity("s-at-start", "s-z", start),
                activity(
                    "s-at-end", "s-z", start + timedelta(days=1, seconds=-1), status="finished"
                ),
                activity("s-before", "s-z", start - timedelta(seconds=1)),
                activity("s-after", "s-z", start + timedelta(days=1)),
                activity("s-other", "s-a", start, kind="实践"),
                activity("s-draft", "c-1", start, status="draft"),
                activity("s-unpublished", "c-1", start, status="unpublished"),
                activity("s-deleted", "s-z", start, deleted_at=start),
            ]
        )


def ids(page):
    return [row["id"] for row in page["list"]]


def test_public_search_is_ordered_paged_and_matches_only_public_content(client, tokens, records):
    page = data(find(client, " 纸鹤 ", pageSize=3))
    assert (page["page"], page["pageSize"], page["total"]) == (1, 3, 7)
    assert ids(page) == ["s-a", "s-z", "s-after"]
    assert page["list"][0] == {
        "type": "club",
        "id": "s-a",
        "title": "公益筹备社",
        "subtitle": "组织纸鹤项目",
    }
    assert page["list"][2]["subtitle"] == "纸鹤剧场社 · 讲座"
    assert ids(data(find(client, "纸鹤", page=2, pageSize=3))) == [
        "s-at-end",
        "s-at-start",
        "s-before",
    ]
    assert ids(data(find(client, "纸鹤", page=3, pageSize=3))) == ["s-other"]
    expected = ["s-after", "s-at-end", "s-at-start", "s-before", "s-other"]
    for role in ("student", "owner", "admin"):
        assert ids(data(find(client, "纸鹤", tokens[role], type="activity"))) == expected
    assert ids(data(find(client, "%_", type="club"))) == ["s-a"]
    assert ids(data(find(client, "标签", type="club"))) == ["s-a"]
    assert ids(data(find(client, "活动介绍", type="activity"))) == expected


def test_search_filters_category_activity_type_and_beijing_date(client, records):
    assert ids(data(find(client, "纸鹤", category="志愿服务"))) == ["s-a", "s-other"]
    assert ids(data(find(client, "纸鹤", type="activity", activityType="实践"))) == ["s-other"]
    dates = {"startDate": "2025-12-01", "endDate": "2025-12-01"}
    assert ids(data(find(client, "纸鹤", category="文化艺术", **dates))) == [
        "s-z",
        "s-at-end",
        "s-at-start",
    ]
    search_errors = [
        {"type": "notice"},
        {"category": "未知"},
        {"activityType": "未知"},
        {"startDate": "2025-12-02", "endDate": "2025-12-01"},
        {"startDate": "2025-02-30"},
        {"page": 0},
        {"pageSize": 101},
    ]
    for params in search_errors:
        assert find(client, "纸鹤", **params).json()["code"] == 1003
    assert find(client, "字" * 201).json()["code"] == 1003


HISTORY = "/api/search/history"


def test_search_history_belongs_to_actor_and_repeat_keeps_id(client, tokens, monkeypatch):
    ticks = iter(datetime(2025, 11, 30, 16) + timedelta(microseconds=i) for i in range(1, 6))
    monkeypatch.setattr("app.routes.search.utcnow", lambda: next(ticks))
    owner = headers(tokens["owner"])
    student = headers(tokens["student"])
    assert data(find(client, "匿名查询"))["total"] == 0
    assert client.get(HISTORY).status_code == 401
    assert data(client.get(HISTORY, headers=student)) == []

    response = find(client, " 摄影 ", tokens["student"])
    assert response.headers["Cache-Control"] == "private, no-store"
    (first,) = data(client.get(HISTORY, headers=student))
    data(find(client, "辩论", tokens["student"]))
    data(find(client, "摄影", tokens["student"]))
    data(find(client, "摄影", tokens["owner"]))
    latest = client.get(HISTORY, headers=student, params={"limit": 1})
    assert latest.headers["Cache-Control"] == "private, no-store"
    (repeat,) = data(latest)
    assert repeat["id"] == first["id"] and repeat["keyword"] == "摄影"
    assert repeat["searchedAt"] > first["searchedAt"]

    own_url = f"{HISTORY}/{first['id']}"
    forbidden = client.delete(own_url, headers=owner).json()
    missing = client.delete(f"{HISTORY}/missing", headers=owner).json()
    assert forbidden == missing == {"code": 1404, "message": "历史记录不存在", "data": None}
    assert data(client.delete(own_url, headers=student)) is None
    assert [row["keyword"] for row in data(client.get(HISTORY, headers=student))] == ["辩论"]
    assert data(client.delete(HISTORY, headers=student)) is None
    assert data(client.get(HISTORY, headers=student)) == []
    assert [row["keyword"] for row in data(client.get(HISTORY, headers=owner))] == ["摄影"]


def test_concurrent_search_requests_deduplicate_history(client, sessions, tokens):
    request_count = 6
    barrier = Barrier(request_count)

    def ask(_):
        barrier.wait(timeout=10)
        return data(find(client, "并发演示", tokens["student"]))

    with ThreadPoolExecutor(max_workers=request_count) as pool:
        assert all(result["total"] == 0 for result in pool.map(ask, range(request_count)))
    with sessions() as db:
        (entry,) = list(db.scalars(select(SearchHistory)))
        assert (entry.user_id, entry.keyword) == ("u-student", "并发演示")
