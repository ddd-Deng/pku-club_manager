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
