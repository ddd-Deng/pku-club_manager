"""公开资料查询使用内存测试数据；语言解析使用假模型。"""

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import discovery
from app.common import BusinessError
from app.models import Activity, Club
from app.platform_data import discover_activities
from app.routes.discovery import ActivityFilters, InterpretSearch, interpret_activity
from tests.fake_llm import FakeLLM


@pytest.fixture
def catalog():
    engine = create_engine("sqlite://")
    Club.__table__.create(engine)
    Activity.__table__.create(engine)
    sessions = sessionmaker(engine)
    with sessions.begin() as db:
        db.add(
            Club(
                id="sport",
                name="篮球社",
                category="体育竞技",
                tags=["篮球"],
                founded_at=date(2015, 1, 1),
            )
        )
        db.flush()
        for index, (hour, status) in enumerate(
            [(3, "published"), (4, "published"), (6, "draft"), (8, "published")]
        ):
            start = datetime(2026, 12, 12, hour)
            db.add(
                Activity(
                    id=str(index),
                    club_id="sport",
                    title="冬季比赛",
                    description="新生可参加",
                    location="体育馆",
                    start_time=start,
                    end_time=start + timedelta(hours=1),
                    type="比赛",
                    status=status,
                    capacity=20,
                )
            )
    yield sessions
    engine.dispose()


def test_search_without_keyword_uses_beijing_start_bounds_and_public_visibility(catalog):
    with catalog() as db:
        result = discover_activities(
            db,
            "",
            "体育竞技",
            "比赛",
            datetime(2026, 12, 12, 12),
            datetime(2026, 12, 12, 16),
            1,
            10,
        )
    assert result["total"] == 1
    assert result["list"][0]["id"] == "1"
    assert result["list"][0]["location"] == "体育馆"


def fake_request(catalog, monkeypatch, answer):
    model = FakeLLM(answer)
    state = SimpleNamespace(
        sessions=catalog, llm=model, settings=SimpleNamespace(llm_user_daily_limit=20)
    )
    calls = []
    monkeypatch.setattr(discovery, "authenticate", lambda request, db: SimpleNamespace(id="test"))
    monkeypatch.setattr(
        discovery, "consume_daily_quota", lambda sessions, user, limit: calls.append((user, limit))
    )
    monkeypatch.setattr(discovery.audit, "record", lambda *a, **kw: None)
    return SimpleNamespace(app=SimpleNamespace(state=state)), model, calls


def test_followup_interpretation_carries_filters_and_consumes_one_call(catalog, monkeypatch):
    request, model, calls = fake_request(
        catalog, monkeypatch, '{"filters":{"activityType":"比赛","category":"体育竞技"}}'
    )
    reply = interpret_activity(
        InterpretSearch(question="只看比赛", filters=ActivityFilters(category="体育竞技")), request
    )
    assert reply["data"]["filters"]["activityType"] == "比赛"
    assert "体育竞技" in model.calls[0][1]["content"]
    assert calls == [("test", 20)]


def test_invalid_model_filters_do_not_turn_into_unrestricted_search(catalog, monkeypatch):
    req, _, _ = fake_request(catalog, monkeypatch, '{"filters":{"status":"draft"}}')
    with pytest.raises(BusinessError) as exc:
        interpret_activity(InterpretSearch(question="查活动"), req)
    assert exc.value.code == 5000
    with pytest.raises(ValidationError):
        ActivityFilters(start="2026-12-13T12:00", end="2026-12-12T12:00")


def test_recommendations_use_public_evidence_and_check_upcoming(catalog):
    from app.platform_data import recommend_public_clubs

    with catalog() as db:
        now = datetime(2026, 12, 12, 3, 30)
        [club] = recommend_public_clubs(db, ["篮球"], [], True, now)
        assert club["id"] == "sport"
        assert club["reasons"][0]["quote"] == "篮球社"
        assert club["activity"]["id"] == "1"
        assert recommend_public_clubs(db, ["篮球"], ["体育竞技"], False, now) == []
        assert recommend_public_clubs(db, ["摄影"], [], False, now) == []
        assert recommend_public_clubs(db, [], [], False, now) == []
        assert recommend_public_clubs(db, ["篮球"], [], True, now + timedelta(days=30)) == []


def test_model_only_receives_active_preferences_and_cannot_supply_recommended_ids(
    catalog, monkeypatch
):
    from app.routes.discovery import RecommendRequest, club_recommendations

    request, model, calls = fake_request(
        catalog, monkeypatch, '```json\n{"interests":["篮球"],"questions":["是否适合新手"]}\n```'
    )
    response = club_recommendations(RecommendRequest(question="喜欢篮球，刚入门"), request)
    [club] = response["data"]["clubs"]
    assert club["id"] == "sport"
    assert response["data"]["preferences"]["questions"] == ["是否适合新手"]
    assert "篮球社" not in model.calls[0][1]["content"]
    assert calls == [("test", 20)]


@pytest.mark.mysql
def test_http_discovery_uses_real_account_quota_and_public_catalog(client, tokens):
    from tests.conftest import headers

    model = FakeLLM('{"filters":{"keyword":"篮球"}}')
    client.app.state.llm = model
    settings = client.app.state.settings
    settings.llm_user_daily_limit = 2
    auth = headers(tokens["student"])
    path = "/api/ai/activity-search/"
    assert client.post(path + "interpret", json={"question": "篮球"}).status_code == 401
    intent = client.post(path + "interpret", headers=auth, json={"question": "搜篮球"}).json()
    assert intent["code"] == 0
    found = client.post(
        path + "results", headers=auth, json={"filters": intent["data"]["filters"]}
    ).json()
    assert found["code"] == 0
    assert any(a["clubName"] == "篮球社" for a in found["data"]["list"])
    model.answer = '{"interests":["篮球"]}'
    url = "/api/ai/club-recommendations"
    rec = client.post(url, headers=auth, json={"question": "喜欢篮球"}).json()
    assert rec["data"]["clubs"][0]["name"] == "篮球社"
    assert client.post(url, headers=auth, json={"question": "还有呢"}).status_code == 429
    assert len(model.calls) == 2


def test_compare_only_selected_clubs_and_public_activity_window(catalog):
    from app.platform_data import compare_public_clubs
    from app.routes.discovery import CompareRequest

    with catalog.begin() as db:
        db.add(Club(id="other", name="其他社团", category="文化艺术", founded_at=date(2018, 1, 1)))
        db.flush()
        a, b = compare_public_clubs(
            db, ["other", "sport"], 14, ["activities", "profile"], datetime(2026, 12, 12, 3, 30)
        )
        assert a["activityCount"] == 0 and b["activityCount"] == 2
        assert [row["id"] for row in b["activities"]] == ["1", "3"]
        assert "recruitment" not in b
        with pytest.raises(BusinessError):
            compare_public_clubs(db, ["sport", "missing"], 14, [], datetime.now())
    with pytest.raises(ValidationError):
        CompareRequest(question="比较", clubIds=["sport", "sport"])
