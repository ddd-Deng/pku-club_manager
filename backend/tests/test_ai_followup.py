"""追问拼接：短追问的检索词前拼上上一轮用户问题。假模型，数据均为虚构。"""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.main import create_app
from app.models import AiAuditLog, AiMessage, Member, User
from app.routes.ai import FOLLOWUP_QUERY_LIMIT, followup_query, previous_sourced_question
from app.security import passwords
from tests.conftest import headers
from tests.fake_llm import FakeLLM
from tests.kb_data import add_document

NO_HIT = "抱歉，在你有权查看的资料里没有找到相关内容。可以换个问法，或直接向社团负责人询问。"


# ---- 纯函数（不需要数据库）----------------------------------------------


def turn(question, refs):
    """一问一答：助手消息的 refs 为送入过的来源。"""
    return [
        SimpleNamespace(role="user", content=question, refs=[]),
        SimpleNamespace(role="assistant", content="回答", refs=refs),
    ]


SOURCE = [{"type": "document", "docId": "meet", "title": "meet.txt", "cited": True}]


def test_previous_question_requires_a_sourced_previous_turn():
    older = turn("旧问题甲", SOURCE)
    assert (
        previous_sourced_question([*older, *turn("例会几点", SOURCE)]) == "例会几点"
    )  # 只看最近一轮
    assert previous_sourced_question([*older, *turn("你好", [])]) is None  # 最近一轮没有来源
    assert previous_sourced_question([]) is None
    assert previous_sourced_question(turn("例会几点", SOURCE)[1:]) is None  # 残缺的历史
    only_platform = [{"type": "activity", "id": "a-1", "title": "交流会", "cited": False}]
    assert previous_sourced_question(turn("近期活动", only_platform)) == "近期活动"  # 来源数>0 即可


def test_short_question_gets_the_previous_question():
    assert followup_query("那地点呢", "例会几点", 15) == "例会几点 那地点呢"


@pytest.mark.parametrize(
    ("question", "previous", "max_chars"),
    [
        ("那地点呢", None, 15),  # 上一轮没有来源或没有上一轮
        ("那地点呢", "", 15),
        ("问" * 16, "例会几点", 15),  # 超过阈值
        ("那地点呢", "例会几点", 0),  # 0 表示关闭
    ],
)
def test_no_concatenation(question, previous, max_chars):
    assert followup_query(question, previous, max_chars) == question


def test_threshold_is_inclusive_and_total_length_is_capped():
    previous = "前" * 300
    assert followup_query("问" * 15, previous, 15).endswith("问" * 15)
    assert followup_query("问" * 16, previous, 15) == "问" * 16
    query = followup_query("那地点呢", previous, 15)
    assert len(query) == FOLLOWUP_QUERY_LIMIT == 200
    assert query == "前" * 195 + " 那地点呢"  # 截短的是上一轮问题，当前问题完整保留


def test_default_threshold_is_fifteen_characters():
    assert Settings(_env_file=None).kb_followup_max_chars == 15


# ---- 问答接口 ------------------------------------------------------------

mysql = pytest.mark.mysql


@pytest.fixture
def llm():
    return FakeLLM("例会每周三。")


@pytest.fixture
def queries(monkeypatch):
    """记录实际用于检索和平台数据触发的查询词。"""
    from app.routes import ai

    seen = {"retrieve": [], "collect": []}
    real_retrieve, real_collect = ai.retrieve, ai.collect

    def retrieve(db, scope, query, *args, **kwargs):
        seen["retrieve"].append(query)
        return real_retrieve(db, scope, query, *args, **kwargs)

    def collect(db, query, *args, **kwargs):
        seen["collect"].append(query)
        return real_collect(db, query, *args, **kwargs)

    monkeypatch.setattr(ai, "retrieve", retrieve)
    monkeypatch.setattr(ai, "collect", collect)
    return seen


def make_client(sessions, llm, **settings):
    values = {"token_secret": "test-secret-" * 4, **settings}
    app = create_app(Settings(_env_file=None, **values), sessions=sessions, run_jobs=False, llm=llm)
    return TestClient(app)


@pytest.fixture
def library(sessions):
    """正文里没有“地点”“那”“呢”，所以单独的“那地点呢”命不中。"""
    with sessions.begin() as db:
        add_document(db, "meet", "例会每周三晚七点在三零五教室举行", title="meet.txt")
    return sessions


@pytest.fixture
def client(library, llm):
    with make_client(library, llm) as test_client:
        yield test_client


def login(client, account):
    response = client.post("/api/auth/login", json={"account": account, "password": "123456"})
    return response.json()["data"]["token"]


def ask(client, token, question, **extra):
    response = client.post(
        "/api/ai/chat", headers=headers(token), json={"question": question, **extra}
    )
    body = response.json()
    assert response.status_code == 200 and body["code"] == 0, body
    return body["data"]


@mysql
def test_short_followup_hits_after_concatenation_but_the_prompt_keeps_the_original(
    client, llm, queries, library
):
    token = login(client, "2024001")
    first = ask(client, token, "例会什么时候举行")
    assert queries["retrieve"] == ["例会什么时候举行"]  # 新对话第一句不拼接
    second = ask(client, token, "那地点呢", conversationId=first["conversationId"])
    assert queries["retrieve"][-1] == "例会什么时候举行 那地点呢"
    assert [ref["docId"] for ref in second["references"]] == ["meet"]
    prompt = llm.calls[-1][-1]["content"]
    assert prompt.endswith("【问题】\n那地点呢")  # 提示词里的问题仍是原文
    assert "例会什么时候举行 那地点呢" not in str(llm.calls[-1])
    with library() as db:
        saved = db.scalars(
            select(AiMessage).where(AiMessage.role == "user").order_by(AiMessage.seq)
        ).all()
        assert [m.content for m in saved] == ["例会什么时候举行", "那地点呢"]  # 保存的是原文
        logs = db.scalars(select(AiAuditLog).order_by(AiAuditLog.created_at)).all()
        assert sorted(log.question_length for log in logs) == [4, 8]  # 审计记录原问题长度


@mysql
def test_without_a_previous_turn_the_same_short_question_has_no_hit(client, llm, queries):
    result = ask(client, login(client, "2024001"), "那地点呢")
    assert result["answer"] == NO_HIT and result["references"] == [] and llm.calls == []
    assert queries["retrieve"] == ["那地点呢"]


@mysql
def test_previous_turn_without_sources_is_not_concatenated(client, llm, queries):
    token = login(client, "2024001")
    first = ask(client, token, "你好呀")  # 上一轮没有任何来源
    assert first["answer"] == NO_HIT and llm.calls == []
    second = ask(client, token, "那地点呢", conversationId=first["conversationId"])
    assert queries["retrieve"][-1] == "那地点呢" and queries["collect"][-1] == "那地点呢"
    assert second["answer"] == NO_HIT and second["references"] == [] and llm.calls == []


@mysql
def test_previous_turn_answered_no_info_is_not_concatenated(library, queries):
    """送入了资料但模型回答“没有相关信息”：这一轮没有保存来源，也不能代表追问的话题。"""
    model = FakeLLM(NO_HIT)
    with make_client(library, model) as client:
        token = login(client, "2024001")
        first = ask(client, token, "例会什么时候举行")
        assert first["answer"] == NO_HIT and len(model.calls) == 1  # 模型被调用过
        ask(client, token, "那地点呢", conversationId=first["conversationId"])
        assert queries["retrieve"][-1] == "那地点呢"
        assert len(model.calls) == 1  # 追问没有拼接，也就没有命中


@mysql
def test_previous_turn_with_sources_is_concatenated_and_nothing_is_added_to_history(
    client, llm, queries
):
    token = login(client, "2024001")
    first = ask(client, token, "例会什么时候举行")
    assert first["references"]  # 上一轮有来源
    ask(client, token, "那地点呢", conversationId=first["conversationId"])
    assert queries["retrieve"][-1] == "例会什么时候举行 那地点呢"
    # 送入模型的历史仍是原来的问答，没有拼接过的问题
    roles_and_text = [(m["role"], m["content"]) for m in llm.calls[-1][1:-1]]
    assert roles_and_text[0] == ("user", "例会什么时候举行")


@mysql
def test_long_question_is_not_concatenated(client, llm, queries):
    token = login(client, "2024001")
    first = ask(client, token, "例会什么时候举行")
    long_question = "我想再确认一下那个具体的位置在哪里"  # 18 个字符
    assert len(long_question) > 15
    result = ask(client, token, long_question, conversationId=first["conversationId"])
    assert queries["retrieve"][-1] == long_question
    assert result["answer"] == NO_HIT


@mysql
def test_only_the_most_recent_previous_question_is_used(client, queries):
    token = login(client, "2024001")
    first = ask(client, token, "例会什么时候举行")
    ask(client, token, "还有别的吗", conversationId=first["conversationId"])
    ask(client, token, "那地点呢", conversationId=first["conversationId"])
    assert queries["retrieve"][-1] == "还有别的吗 那地点呢"  # 不含更早的“例会什么时候举行”


@mysql
def test_concatenated_query_is_capped_at_200_characters(client, queries):
    token = login(client, "2024001")
    first = ask(client, token, "例会" + "详" * 298)
    ask(client, token, "那地点呢", conversationId=first["conversationId"])
    query = queries["retrieve"][-1]
    assert len(query) == 200 and query.endswith(" 那地点呢") and query.startswith("例会详")


@mysql
def test_threshold_is_configurable(library, llm, queries):
    question = "那个具体的位置在哪里呀"  # 11 个字符
    assert len(question) == 11
    for limit, expect_joined in ((10, False), (11, True), (0, False)):
        queries["retrieve"].clear()
        with make_client(library, llm, kb_followup_max_chars=limit) as test_client:
            token = login(test_client, "2024001")
            first = ask(test_client, token, "例会什么时候举行")
            ask(test_client, token, question, conversationId=first["conversationId"])
        assert (queries["retrieve"][-1] != question) is expect_joined, limit


@mysql
def test_client_cannot_supply_a_previous_question(client, llm, queries):
    """请求体不接受任何历史字段；没有服务端对话时，短问题只会按原样检索。"""
    token = login(client, "2024001")
    for extra in (
        {"history": [{"role": "user", "content": "例会什么时候举行"}]},
        {"previousQuestion": "例会什么时候举行"},
    ):
        response = client.post(
            "/api/ai/chat", headers=headers(token), json={"question": "那地点呢", **extra}
        )
        assert response.json()["code"] != 0  # 多余字段被拒绝
    assert queries["retrieve"] == [] and llm.calls == []
    result = ask(client, token, "那地点呢")
    assert queries["retrieve"] == ["那地点呢"] and result["answer"] == NO_HIT


@mysql
def test_other_users_conversation_cannot_provide_a_previous_question(client, queries):
    owner = login(client, "2024001")
    first = ask(client, owner, "例会什么时候举行")
    other = login(client, "2021002")
    response = client.post(
        "/api/ai/chat",
        headers=headers(other),
        json={"question": "那地点呢", "conversationId": first["conversationId"]},
    )
    assert response.json()["code"] == 1404
    assert queries["retrieve"] == ["例会什么时候举行"]  # 第二次请求没有进入检索


@mysql
def test_truncated_turns_do_not_take_part_in_concatenation(library, llm, queries):
    """上一轮引用的资料已失效（用户失去权限）时，该轮被截断，不能再拿来拼接。"""
    with library.begin() as db:
        db.add(
            User(
                id="u-mem",
                name="假会员",
                student_no="2024055",
                email="mem@example.test",
                password_hash=passwords.hash("123456"),
            )
        )
        db.flush()
        db.add(Member(id="m-temp", club_id="c-1", user_id="u-mem", role="member"))
        add_document(db, "inner", "内部手册每周四更新", visibility="member", title="inner.txt")
    with make_client(library, llm) as client:
        token = login(client, "2024055")
        first = ask(client, token, "内部手册什么时候更新")
        assert [ref["docId"] for ref in first["references"]] == ["inner"]
        ask(client, token, "那地点呢", conversationId=first["conversationId"])
        assert queries["retrieve"][-1] == "内部手册什么时候更新 那地点呢"  # 权限还在：拼接
        with library.begin() as db:
            db.delete(db.get(Member, "m-temp"))
        calls = len(llm.calls)
        result = ask(client, token, "那地点呢", conversationId=first["conversationId"])
        assert queries["retrieve"][-1] == "那地点呢"  # 第一轮已失效，整段历史被截断，不拼接
        assert result["answer"] == NO_HIT and len(llm.calls) == calls


@mysql
def test_platform_data_triggers_use_the_same_concatenated_query(client, llm, queries):
    token = login(client, "2024001")
    first = ask(client, token, "近期有什么活动")
    assert "类型：活动" in llm.calls[-1][-1]["content"]
    ask(client, token, "那时间呢", conversationId=first["conversationId"])
    assert queries["collect"][-1] == "近期有什么活动 那时间呢"
    prompt = llm.calls[-1][-1]["content"]
    assert "类型：活动" in prompt and prompt.endswith("【问题】\n那时间呢")
    new = ask(client, token, "那时间呢")  # 另一个新对话里同样的话不会触发
    assert new["answer"] == NO_HIT
