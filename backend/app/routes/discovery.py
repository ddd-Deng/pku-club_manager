from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Request
from pydantic import Field, model_validator

from app.common import ok, utcnow
from app.discovery import Question, interpret
from app.platform_data import (
    BEIJING,
    compare_public_clubs,
    discover_activities,
    recommend_public_clubs,
)
from app.schemas import ActivityType, Category, Payload
from app.security import CurrentUser, Db

router = APIRouter(prefix="/api/ai", tags=["AI 发现"])


class ActivityFilters(Payload):
    keyword: Annotated[str, Field(max_length=100)] = ""
    category: Category | None = None
    activity_type: ActivityType | None = None
    start: datetime | None = None
    end: datetime | None = None

    @model_validator(mode="after")
    def local_interval(self):
        for value in (self.start, self.end):
            if value and (value.tzinfo is not None or not 1000 < value.year < 9999):
                raise ValueError("时间须为北京时间的本地日期时间")
        if self.start and self.end and self.end <= self.start:
            raise ValueError("结束时间须晚于开始时间")
        return self


class InterpretSearch(Payload):
    question: Question
    filters: ActivityFilters = Field(default_factory=ActivityFilters)


class SearchIntent(Payload):
    filters: ActivityFilters
    notice: Annotated[str, Field(max_length=250)] = ""


class SearchPage(Payload):
    filters: ActivityFilters
    page: Annotated[int, Field(ge=1, le=1000000)] = 1
    page_size: Annotated[int, Field(ge=1, le=50)] = 10


Term = Annotated[str, Field(min_length=1, max_length=50)]


class ClubPreferences(Payload):
    interests: Annotated[list[Term], Field(max_length=8)]
    avoid: Annotated[list[Term], Field(max_length=8)] = Field(default_factory=list)
    upcoming: bool = False
    questions: Annotated[list[Term], Field(max_length=5)] = Field(default_factory=list)


class RecommendRequest(Payload):
    question: Question


@router.post("/club-recommendations")
def club_recommendations(payload: RecommendRequest, request: Request):
    prefs = interpret(
        request,
        payload.question,
        "从学生主动描述中提取用于匹配社团公开资料的兴趣关键词，比如摄影、户外。"
        "仅提取明确的正向兴趣，避免的兴趣放入 avoid，不把新手、时间、费用、参加频率写成兴趣。"
        "希望近期有活动时 upcoming=true（近30天）。"
        "把需要核实的约束写成简短 questions，例如是否适合零基础。"
        "不要给出社团名称或推荐理由，除非用户点名该社团作为兴趣。",
        {},
        ClubPreferences,
    )
    with request.app.state.sessions() as db:
        clubs = recommend_public_clubs(db, prefs.interests, prefs.avoid, prefs.upcoming, utcnow())
    return ok({"clubs": clubs, "preferences": prefs.model_dump(by_alias=True)})


@router.post("/activity-search/interpret")
def interpret_activity(payload: InterpretSearch, request: Request):
    result = interpret(
        request,
        payload.question,
        "你解析校园活动搜索。结合北京时间和星期，把相对日期转换为活动开始时间区间 [start,end)，"
        "日期时间不带时区。周末为周六、周日，整天的结束边界用次日零点。"
        "追问沿用上次条件，仅改用户要求的部分。keyword 仅填主题（如篮球），没有主题时留空。"
        "体育对应体育竞技；比赛是活动类型。如果条件不能准确表达，notice 写明哪些条件尚未筛选。"
        "不生成活动名称、答案或链接。",
        {
            "beijingNow": datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M %A"),
            "previous": payload.filters.model_dump(mode="json", by_alias=True, exclude_none=True),
        },
        SearchIntent,
    )
    return ok(result.model_dump(mode="json", by_alias=True, exclude_none=True))


@router.post("/activity-search/results")
def activity_results(payload: SearchPage, db: Db, user: CurrentUser):
    f = payload.filters
    return ok(
        discover_activities(
            db,
            f.keyword,
            f.category,
            f.activity_type,
            f.start,
            f.end,
            payload.page,
            payload.page_size,
        )
    )


class ComparisonCriteria(Payload):
    days: Annotated[int, Field(ge=1, le=365)] = 14
    fields: Annotated[
        list[Literal["activities", "recruitment", "profile"]], Field(min_length=1, max_length=3)
    ]
    note: Annotated[str, Field(max_length=180)] = ""


class CompareRequest(Payload):
    question: Question
    club_ids: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=36)]], Field(min_length=2, max_length=3)
    ]
    previous: ComparisonCriteria | None = None

    @model_validator(mode="after")
    def distinct_clubs(self):
        if len(set(self.club_ids)) != len(self.club_ids):
            raise ValueError("请选不同的社团")
        return self


@router.post("/club-comparison")
def compare_clubs(payload: CompareRequest, request: Request):
    criteria = interpret(
        request,
        payload.question,
        "解析比较所选社团的要求。询问未来活动选 activities，招新、入门要求选 recruitment，"
        "兴趣或简介选 profile。days 是从现在起的天数，未来两周为14。保留用户要求沿用的条件。"
        "未支持的条件在 note 中说明，不作事实判断。无特定要求时比较全部三项。",
        {"previous": payload.previous.model_dump() if payload.previous else {}},
        ComparisonCriteria,
    )
    now = utcnow()
    with request.app.state.sessions() as db:
        clubs = compare_public_clubs(db, payload.club_ids, criteria.days, criteria.fields, now)
    return ok({"criteria": criteria.model_dump(), "clubs": clubs})
