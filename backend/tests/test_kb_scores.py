"""本机检索打分调试脚本。"""

import importlib.util

import pytest

from app.config import BACKEND_DIR
from tests.kb_data import add_document

spec = importlib.util.spec_from_file_location("kb_scores", BACKEND_DIR / "scripts/kb_scores.py")
kb_scores = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kb_scores)

LOCAL = "mysql+pymysql://u:fake-password@127.0.0.1:3307/campus_club_test"


@pytest.mark.parametrize(
    "url",
    [
        "mysql+pymysql://u:p@db.example.invalid:3306/campus_club",
        "mysql+pymysql://u:p@127.0.0.1:13307/campus_club",  # 共享开发库隧道
        "mysql+pymysql://u:p@localhost:14307/campus_club",
        "",
    ],
    ids=["remote", "shared-13307", "shared-14307", "unset"],
)
def test_only_a_local_non_shared_database_is_allowed(url):
    with pytest.raises(SystemExit):
        kb_scores.check_database(url)


def test_target_description_hides_credentials():
    assert kb_scores.check_database(LOCAL) == "127.0.0.1:3307/campus_club_test"


@pytest.mark.mysql
def test_prints_titles_and_scores_within_permission_but_no_content(sessions, capsys, tmp_path):
    with sessions.begin() as db:
        add_document(db, "open", "社团例会每周三举行 BODY-OPEN", title="例会通知.txt")
        add_document(
            db, "boss", "社团例会交接 BODY-BOSS", visibility="manager", title="交接清单.txt"
        )

    def run(*arguments):
        kb_scores.report(sessions, kb_scores.parse([*arguments]), min_score=0, top_k=3)
        return capsys.readouterr().out

    public = run("社团例会时间")
    assert "例会通知.txt" in public and "交接清单" not in public
    owner = run("社团例会时间", "--account", "2021002")
    assert "例会通知.txt" in owner and "交接清单.txt" in owner
    assert "BODY-" not in public + owner
    scores = [float(line.split()[1]) for line in owner.splitlines() if line[:1].isdigit()]
    assert len(scores) == 2 and scores == sorted(scores, reverse=True) and scores[-1] > 0
    assert "没有命中" in run("火星基地气象")
    assert "整句匹配" in run("晚", "--account", "2021002") or "没有命中" in run("晚")
    with pytest.raises(SystemExit):
        run("社团例会", "--account", "nobody")
    assert list(tmp_path.iterdir()) == []
