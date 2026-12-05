"""知识库权限范围测试。需要显式的 campus_club_test MySQL 数据库的用例标记为 mysql。"""

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import mysql
from sqlalchemy.exc import IntegrityError

from app.common import BusinessError, fail, utcnow
from app.models import Application, KbChunk, KbDocument, Member, User
from app.permissions import (
    LEVELS,
    MEMBER_ROLE_LEVELS,
    Scope,
    allowed_scope,
    chunk_filter,
    document_list_filter,
    require_club,
)
from tests.conftest import headers

ALL = set(LEVELS)


def test_levels_are_four_and_ordered():
    assert sorted(LEVELS, key=LEVELS.get) == ["public", "member", "officer", "manager"]
    assert Scope().level("c-1") == LEVELS["public"]


def test_filter_is_sql_where_and_club_id_only_narrows():
    def sql(clause):
        query = select(KbChunk.id).where(clause)
        return str(query.compile(dialect=mysql.dialect(), compile_kwargs={"literal_binds": True}))

    assert "c-2" not in sql(chunk_filter(Scope({"c-1": 4})))
    narrowed = sql(chunk_filter(Scope(), "c-2"))
    assert "kb_chunks.club_id = 'c-2'" in narrowed
    assert "'manager'" not in narrowed and "'member'" not in narrowed


class RowsDb:
    """按给定顺序返回成员行；唯一约束使真实库无法构造重复行。"""

    def __init__(self, rows=()):
        self.rows = list(rows)

    def execute(self, query):
        return self.rows

    def get(self, model, key):
        return None


@pytest.mark.parametrize(
    "roles",
    [
        ("officer", "member"),
        ("member", "officer"),
        ("owner", "member"),
        ("member", "owner"),
        ("officer", "owner", "member"),
    ],
)
def test_duplicate_member_rows_take_highest_level_in_any_order(roles):
    user = User(id="u-x", role="student", club_id=None)
    scope = allowed_scope(RowsDb(("c-1", role) for role in roles), user)
    assert scope.level("c-1") == max(MEMBER_ROLE_LEVELS[role] for role in roles)


def test_fail_raises_instead_of_returning():
    with pytest.raises(BusinessError) as error:
        fail(1404, "社团不存在")
    assert (error.value.code, error.value.status) == (1404, 200)


def test_require_club_raises_1404_when_missing():
    with pytest.raises(BusinessError) as error:
        require_club(RowsDb(), "c-missing")
    assert (error.value.code, error.value.status) == (1404, 200)


@pytest.fixture
def knowledge(sessions):
    """每个社团四个级别各一份文档和片段；另造成员、骨干两个假账号。"""
    with sessions.begin() as db:
        for user_id, number in (("u-member", "9000001"), ("u-officer", "9000002")):
            db.add(
                User(
                    id=user_id,
                    name=user_id,
                    student_no=number,
                    email=f"{user_id}@example.test",
                    password_hash="not-a-real-hash",
                )
            )
        db.flush()
        db.add(Member(club_id="c-1", user_id="u-member", role="member"))
        db.add(Member(club_id="c-1", user_id="u-officer", role="officer"))
        for club_id in ("c-1", "c-2"):
            for visibility in LEVELS:
                doc_id = f"{club_id}-{visibility}"
                db.add(
                    KbDocument(
                        id=doc_id,
                        club_id=club_id,
                        title=f"{doc_id}.txt",
                        filename=f"{doc_id}.txt",
                        size=1,
                        visibility=visibility,
                        uploaded_by="u-admin",
                    )
                )
                db.flush()
                db.add(
                    KbChunk(
                        document_id=doc_id,
                        club_id=club_id,
                        visibility=visibility,
                        chunk_index=0,
                        content="演示片段",
                    )
                )
    return sessions


def retrievable(sessions, user_id, club_id=None) -> set[str]:
    with sessions() as db:
        scope = allowed_scope(db, db.get(User, user_id))
        return set(db.scalars(select(KbChunk.document_id).where(chunk_filter(scope, club_id))))


def docs(club_id, *levels) -> set[str]:
    return {f"{club_id}-{level}" for level in levels}


PUBLIC = docs("c-1", "public") | docs("c-2", "public")


@pytest.mark.mysql
@pytest.mark.parametrize(
    ("user_id", "own_levels"),
    [
        ("u-student", ("public",)),  # 非成员
        ("u-member", ("public", "member")),  # 检索不到 officer、manager
        ("u-officer", ("public", "member", "officer")),  # 检索不到 manager
        ("u-club", ("public", "member", "officer", "manager")),  # 社长
        ("u-admin", ("public",)),  # admin 无额外权限
    ],
)
def test_retrieval_matrix(knowledge, user_id, own_levels):
    assert retrievable(knowledge, user_id) == docs("c-1", *own_levels) | docs("c-2", "public")


@pytest.mark.mysql
def test_club_id_narrows_without_raising_level(knowledge):
    assert retrievable(knowledge, "u-student", "c-1") == docs("c-1", "public")
    assert retrievable(knowledge, "u-club", "c-2") == docs("c-2", "public")
    assert retrievable(knowledge, "u-club", "c-1") == docs("c-1", *ALL)


@pytest.mark.mysql
@pytest.mark.parametrize("role", ["owner", "clubAdmin"])
def test_owner_row_and_club_admin_each_grant_manager(knowledge, role):
    with knowledge.begin() as db:
        if role == "owner":
            db.add(Member(club_id="c-2", user_id="u-student", role="owner"))
        else:
            user = db.get(User, "u-student")
            user.role, user.club_id = "clubAdmin", "c-2"
    assert retrievable(knowledge, "u-student", "c-2") == docs("c-2", *ALL)


@pytest.mark.mysql
def test_admin_membership_follows_member_rules(knowledge):
    with knowledge.begin() as db:
        db.add(Member(club_id="c-2", user_id="u-admin", role="member"))
    assert retrievable(knowledge, "u-admin") == PUBLIC | docs("c-2", "member")


@pytest.mark.mysql
def test_admin_lists_all_metadata_but_others_follow_scope(knowledge):
    with knowledge.begin() as db:
        db.get(KbDocument, "c-2-manager").deleted_at = utcnow()

    def listed(user_id, club_id=None):
        with knowledge() as db:
            user = db.get(User, user_id)
            clause = document_list_filter(user, allowed_scope(db, user), club_id)
            return set(db.scalars(select(KbDocument.id).where(clause)))

    live = (docs("c-1", *ALL) | docs("c-2", *ALL)) - {"c-2-manager"}
    assert listed("u-admin") == live
    assert listed("u-admin", "c-2") == docs("c-2", "public", "member", "officer")
    assert listed("u-student") == PUBLIC
    assert listed("u-member") == PUBLIC | docs("c-1", "member")


@pytest.mark.mysql
def test_unknown_club_is_not_found(sessions):
    with sessions() as db:
        assert require_club(db, "c-1").id == "c-1"
        with pytest.raises(BusinessError) as error:
            require_club(db, "c-missing")
    assert (error.value.code, error.value.status) == (1404, 200)


@pytest.mark.mysql
def test_soft_deleted_document_is_not_retrievable_even_with_chunks(knowledge):
    with knowledge.begin() as db:
        for doc_id in ("c-1-public", "c-1-manager"):
            db.get(KbDocument, doc_id).deleted_at = utcnow()
    with knowledge() as db:
        remaining = set(db.scalars(select(KbChunk.document_id)))
    assert {"c-1-public", "c-1-manager"} <= remaining  # 片段仍在
    assert retrievable(knowledge, "u-club", "c-1") == docs("c-1", "member", "officer")
    assert retrievable(knowledge, "u-student") == docs("c-2", "public")


@pytest.mark.mysql
@pytest.mark.parametrize("user_id", ["u-member", "u-officer"])
def test_removed_member_falls_back_to_public(client, tokens, knowledge, user_id):
    with knowledge() as db:
        member_id = db.scalar(select(Member.id).where(Member.user_id == user_id))
    response = client.put(
        f"/api/clubs/c-1/members/{member_id}",
        json={"action": "remove"},
        headers=headers(tokens["owner"]),
    )
    assert response.json()["code"] == 0, response.json()
    assert retrievable(knowledge, user_id, "c-1") == docs("c-1", "public")


@pytest.mark.mysql
def test_rejected_applicant_only_sees_public(client, tokens, knowledge):
    applied = client.post(
        "/api/clubs/c-1/applications",
        json={"message": "演示申请"},
        headers=headers(tokens["student"]),
    ).json()
    assert applied["code"] == 0, applied
    rejected = client.put(
        f"/api/clubs/c-1/applications/{applied['data']['id']}",
        json={"action": "reject"},
        headers=headers(tokens["owner"]),
    ).json()
    assert rejected["code"] == 0, rejected
    with knowledge() as db:
        assert db.get(Application, applied["data"]["id"]).status == "rejected"
    assert retrievable(knowledge, "u-student", "c-1") == docs("c-1", "public")


@pytest.mark.mysql
def test_levels_are_computed_per_club(knowledge):
    with knowledge.begin() as db:
        db.add(Member(club_id="c-2", user_id="u-officer", role="member"))
    with knowledge() as db:
        scope = allowed_scope(db, db.get(User, "u-officer"))
    assert (scope.level("c-1"), scope.level("c-2")) == (LEVELS["officer"], LEVELS["member"])
    in_c1 = docs("c-1", "public", "member", "officer")
    in_c2 = docs("c-2", "public", "member")
    assert retrievable(knowledge, "u-officer", "c-1") == in_c1
    assert retrievable(knowledge, "u-officer", "c-2") == in_c2
    assert retrievable(knowledge, "u-officer") == in_c1 | in_c2


@pytest.mark.mysql
@pytest.mark.parametrize("roles", [("officer", "member"), ("member", "officer")])
def test_database_rejects_second_member_row_for_same_club(sessions, roles):
    first, second = roles
    with sessions.begin() as db:
        db.add(Member(club_id="c-2", user_id="u-student", role=first))
    with pytest.raises(IntegrityError, match="uq_member_club_user"), sessions.begin() as db:
        db.add(Member(club_id="c-2", user_id="u-student", role=second))
    with sessions() as db:
        assert (
            allowed_scope(db, db.get(User, "u-student")).level("c-2") == MEMBER_ROLE_LEVELS[first]
        )
