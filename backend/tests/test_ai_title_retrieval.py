"""标题检索：权限先于标题匹配，以及与全文检索结果的合并。数据均为虚构。"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.main import create_app
from app.models import AiAuditLog, KbChunk, KbDocument, User
from app.permissions import allowed_scope
from app.retrieval import TITLE_SCORE, retrieve, search, search_documents
from app.security import passwords
from tests.conftest import headers
from tests.fake_llm import FakeLLM
from tests.kb_data import add_document, add_user

pytestmark = pytest.mark.mysql

NO_HIT = "抱歉，在你有权查看的资料里没有找到相关内容。可以换个问法，或直接向社团负责人询问。"


def add_chunks(db, doc_id, club_id, visibility, texts):
    for index, text in enumerate(texts, 1):
        db.add(
            KbChunk(
                document_id=doc_id,
                club_id=club_id,
                visibility=visibility,
                chunk_index=index,
                content=text,
            )
        )


@pytest.fixture
def library(sessions):
    """正文里都不含标题中的词，只能靠标题命中。"""
    with sessions.begin() as db:
        add_user(db, "u-member", "9000001", "c-1", "member")
        add_user(db, "u-officer", "9000002", "c-1", "officer")
        add_document(db, "pub", "每周三晚七点集合", title="02_公开_例会通知.txt")
        add_document(
            db, "mem", "借用相机须提前登记", title="03_会员_器材借用办法.txt", visibility="member"
        )
        add_document(
            db, "off", "新人需提交作品集", title="04_骨干_招新说明.md", visibility="officer"
        )
        add_document(
            db, "mgr", "全年经费共计一万元", title="05_管理者_预算表.txt", visibility="manager"
        )
        add_document(db, "c2", "周五晚排练", title="06_公开_街舞排练表.txt", club_id="c-2")
        add_document(db, "gone", "去年的总结", title="07_公开_往年总结.txt")
        add_document(db, "generic1", "无关正文甲", title="社团资料.txt")
        add_document(db, "generic2", "无关正文乙", title="社团说明.txt")
    with sessions.begin() as db:
        db.get(KbDocument, "gone").deleted_at = db.scalar(select(KbDocument.created_at))
    return sessions


def docs(sessions, user_id, query, club_id=None, **options) -> set[str]:
    with sessions() as db:
        scope = allowed_scope(db, db.get(User, user_id))
        return {chunk.document_id for chunk in retrieve(db, scope, query, club_id, **options)}


def test_public_document_is_found_by_title_alone(library):
    assert docs(library, "u-student", "例会通知里写了什么") == {"pub"}
    assert docs(library, "u-student", "例会通知里写了什么", top_k=3) == {"pub"}
    with library() as db:  # 正文检索本身找不到它
        scope = allowed_scope(db, db.get(User, "u-student"))
        assert search(db, scope, "例会通知里写了什么") == []


@pytest.mark.parametrize(
    ("query", "visible_to"),
    [
        ("器材借用办法怎么借", {"u-member", "u-officer", "u-club"}),
        ("招新说明里写了什么", {"u-officer", "u-club"}),
        ("预算表是多少", {"u-club"}),
    ],
)
def test_title_match_follows_visibility_levels(library, query, visible_to):
    everyone = ("u-student", "u-admin", "u-member", "u-officer", "u-club")
    for user_id in everyone:
        found = docs(library, user_id, query)
        assert bool(found) == (user_id in visible_to), (user_id, found)


def test_admin_gets_nothing_extra_from_titles(library):
    for query in ("器材借用办法", "招新说明里写了什么", "预算表是多少", "街舞排练表"):
        found = docs(library, "u-admin", query)
        assert found <= {"c2"}  # 只有公开文档


def test_inaccessible_titles_do_not_influence_the_result(library):
    """无权文档的标题既不命中，也不会因为“排名更高”挤掉可见文档。"""
    with library.begin() as db:
        add_document(db, "twin", "无关正文丙", title="08_公开_招新说明.txt")
    # 学生看不到骨干级“招新说明”，只会命中同名的公开文档
    assert docs(library, "u-student", "招新说明里写了什么") == {"twin"}
    assert docs(library, "u-officer", "招新说明里写了什么", top_k=10) == {"off", "twin"}


def test_soft_deleted_document_is_not_matched(library):
    with library() as db:
        assert db.get(KbDocument, "gone").deleted_at is not None
        assert db.scalar(select(KbChunk.id).where(KbChunk.document_id == "gone"))
    assert docs(library, "u-club", "往年总结里写了什么") == set()


def test_club_id_only_narrows_title_matching(library):
    assert docs(library, "u-student", "街舞排练表") == {"c2"}
    assert docs(library, "u-student", "街舞排练表", "c-2") == {"c2"}
    assert docs(library, "u-student", "街舞排练表", "c-1") == set()
    # 指定社团不会让低级别用户看到更高级别的标题命中
    assert docs(library, "u-student", "招新说明里写了什么", "c-1") == set()


def test_generic_titles_are_not_matched_by_generic_questions(library):
    for query in ("社团有哪些资料", "社团资料说明通知文档", "有哪些社团"):
        assert docs(library, "u-club", query) == set()


def test_title_hits_are_limited_ranked_first_and_deduplicated(library):
    with library.begin() as db:
        for number, name in enumerate(("须知", "日程", "预算"), 10):
            doc = f"cap{number}"
            add_document(db, doc, "摄影采风第一段", title=f"{number}_公开_摄影采风{name}.txt")
            add_chunks(db, doc, "c-1", "public", ["第二段", "第三段", "第四段"])
    with library() as db:
        scope = allowed_scope(db, db.get(User, "u-student"))
        found = retrieve(db, scope, "摄影采风", top_k=10)
        titled = [chunk for chunk in found if chunk.score == TITLE_SCORE]
        assert {chunk.document_id for chunk in titled}.__len__() == 2  # 至多 2 个文档
        for doc in {chunk.document_id for chunk in titled}:
            assert [c.content for c in titled if c.document_id == doc][:2] == [
                "摄影采风第一段",
                "第二段",
            ] and sum(c.document_id == doc for c in titled) == 2  # 每个文档开头 2 个片段
        assert found[: len(titled)] == titled  # 标题命中排在前面
        keys = [(chunk.document_id, chunk.content) for chunk in found]
        assert len(keys) == len(set(keys))  # 与全文结果去重
        assert len(retrieve(db, scope, "摄影采风", top_k=3)) == 3  # 总数仍受 top_k 限制
        assert all(c.score != TITLE_SCORE for c in retrieve(db, scope, "摄影采风", top_k=1))


def test_title_hits_ignore_min_score_but_fulltext_hits_do_not(library):
    with library() as db:
        scope = allowed_scope(db, db.get(User, "u-student"))
        found = retrieve(db, scope, "例会通知里写了什么", min_score=1e9)
        assert [chunk.score for chunk in found] == [TITLE_SCORE]


def test_document_search_endpoint_is_unchanged(library):
    """/documents/search 的关键词本来就按标题子串匹配，不使用问答的模糊标题规则。"""
    with library() as db:
        scope = allowed_scope(db, db.get(User, "u-student"))
        assert {d.id for d in search_documents(db, scope, "例会通知")} == {"pub"}
        assert search_documents(db, scope, "例会通知里写了什么") == []  # 不会被长句模糊命中


# ---- 问答接口 ------------------------------------------------------------


@pytest.fixture
def llm():
    return FakeLLM("按标题找到的资料")


@pytest.fixture
def client(library, llm, monkeypatch):
    # 本文件只验证知识库路径；“招新”等词不应再带入平台数据
    monkeypatch.setattr("app.routes.ai.collect", lambda *args, **kwargs: [])
    settings = Settings(_env_file=None, token_secret="test-secret-" * 4)
    with TestClient(create_app(settings, sessions=library, run_jobs=False, llm=llm)) as test_client:
        yield test_client


def login(client, sessions, account, name=None):
    if name:
        with sessions.begin() as db:
            user = db.get(User, name)
            user.password_hash = passwords.hash("123456")
    response = client.post("/api/auth/login", json={"account": account, "password": "123456"})
    return response.json()["data"]["token"]


def ask(client, token, question):
    response = client.post("/api/ai/chat", headers=headers(token), json={"question": question})
    body = response.json()
    assert response.status_code == 200 and body["code"] == 0, body
    return body["data"]


def test_student_cannot_reach_restricted_documents_through_titles_in_chat(client, library, llm):
    student = login(client, library, "2024001")
    result = ask(client, student, "招新说明里写了什么")
    assert result["answer"] == NO_HIT and result["references"] == [] and llm.calls == []
    for question in ("预算表是多少", "器材借用办法怎么借"):
        assert ask(client, student, question)["answer"] == NO_HIT
    assert llm.calls == []  # 没有命中就不调用模型


def test_officer_gets_the_officer_document_but_not_the_manager_one(client, library, llm):
    officer = login(client, library, "9000002", name="u-officer")
    result = ask(client, officer, "招新说明里写了什么")
    assert [ref["docId"] for ref in result["references"]] == ["off"]
    assert "新人需提交作品集" in llm.calls[-1][-1]["content"]
    assert ask(client, officer, "预算表是多少")["answer"] == NO_HIT


def test_admin_cannot_read_restricted_documents_through_titles(client, library, llm):
    admin = login(client, library, "admin")
    for question in ("招新说明里写了什么", "预算表是多少", "器材借用办法怎么借"):
        assert ask(client, admin, question)["answer"] == NO_HIT
    assert llm.calls == []


def test_audit_counts_title_hits_without_titles(client, library, llm):
    ask(client, login(client, library, "2024001"), "例会通知里写了什么")
    with library() as db:
        log = db.scalars(select(AiAuditLog)).one()
    assert (log.status, log.hit_count, log.ref_doc_ids) == ("ok", 1, ["pub"])
    assert "例会通知" not in str([log.club_id, log.model, log.conversation_id])


def test_title_chunks_leave_room_for_fulltext_results(library):
    """标题片段至多 top_k-1 个，且最佳命中的文档优先取它开头的 2 个片段。"""
    with library.begin() as db:
        add_document(db, "best", "摄影采风须知第一段", title="20_公开_摄影采风须知.txt")
        add_chunks(db, "best", "c-1", "public", ["须知第二段", "须知第三段"])
        add_document(db, "near", "摄影采风日程第一段", title="21_公开_摄影采风日程.txt")
        add_chunks(db, "near", "c-1", "public", ["日程第二段"])
        add_document(db, "text", "无关标题的正文提到摄影采风须知", title="22_公开_其他.txt")
    with library() as db:
        scope = allowed_scope(db, db.get(User, "u-student"))
        query = "摄影采风须知是什么"  # best 完整命中（规则 A），near 只有公共子串（规则 B）
        for top_k, titled in ((3, 2), (2, 1), (1, 0), (5, 4)):
            found = retrieve(db, scope, query, top_k=top_k)
            assert sum(c.score == TITLE_SCORE for c in found) == titled, top_k
            assert len(found) <= top_k
        three = retrieve(db, scope, query, top_k=3)
        assert [(c.document_id, c.content) for c in three[:2]] == [
            ("best", "摄影采风须知第一段"),
            ("best", "须知第二段"),
        ]  # 最佳命中文档的前 2 个片段
        assert three[2].score != TITLE_SCORE  # 剩下的位置是全文结果
        two = retrieve(db, scope, query, top_k=2)
        assert (two[0].document_id, two[0].content) == ("best", "摄影采风须知第一段")


def test_generic_words_split_titles_into_core_words(library):
    """“招新”能命中“招新说明汇总表”；“社团”不命中“社团章程”；泛词本身不命中。"""
    with library.begin() as db:
        add_document(db, "sheet", "无关正文丁", title="09_公开_招新说明汇总表.xlsx")
        add_document(db, "rules", "无关正文戊", title="10_公开_社团章程.pdf")
        add_document(db, "intro", "无关正文己", title="11_公开_社团简介.docx")
    assert docs(library, "u-student", "招新什么时候截止") == {"sheet"}
    assert docs(library, "u-student", "汇总表里有什么") == {"sheet"}
    assert docs(library, "u-student", "社团有哪些") == set()  # 只因“社团”不命中章程
    assert docs(library, "u-student", "章程里怎么规定") == {"rules"}
    assert docs(library, "u-student", "社团简介是什么") == set()  # 全是泛词
    assert docs(library, "u-student", "有哪些资料、说明、通知和简介") == set()
    # 学生看不到骨干级的“招新说明”，骨干能看到；两者都不受对方影响
    assert docs(library, "u-officer", "招新什么时候截止", top_k=10) == {"sheet", "off"}
