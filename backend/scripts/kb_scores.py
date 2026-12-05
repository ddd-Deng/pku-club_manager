"""本机调试：打印一个问题命中的各片段所属文档标题和相关度分数，用于确定 KB_MIN_SCORE。

只读；不写任何文件；不打印片段正文。输出含文档标题，不要提交或粘贴到公开场合。

用法（在 backend/ 中，DATABASE_URL 指向本机数据库）：
    .venv/bin/python scripts/kb_scores.py "例会什么时候举行" --account 2024001
"""

import argparse

from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.db import session_factory
from app.models import User
from app.permissions import Scope, allowed_scope
from app.retrieval import search

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
# 共享开发库经 SSH 隧道映射到本机的端口
SHARED_TUNNEL_PORTS = {13307, 14307}


def check_database(url: str) -> str:
    """只允许本机数据库；返回不含账号密码的目标描述。"""
    parsed = make_url(url) if url else None
    if parsed is None or parsed.host not in LOCAL_HOSTS or parsed.port in SHARED_TUNNEL_PORTS:
        raise SystemExit("只能用于本机数据库（不含共享开发库的隧道端口）；请检查 DATABASE_URL")
    return f"{parsed.host}:{parsed.port}/{parsed.database}"


def parse(arguments: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="打印检索命中的文档标题和相关度分数")
    parser.add_argument("question")
    parser.add_argument("--account", help="按该学号的权限检索；省略则只看公开资料")
    parser.add_argument("--club", help="限定社团 ID")
    parser.add_argument("--top", type=int, default=20, help="最多打印的片段数")
    return parser.parse_args(arguments)


def report(sessions, options: argparse.Namespace, min_score: float, top_k: int) -> None:
    with sessions() as db:
        scope = Scope()
        if options.account:
            user = db.scalar(select(User).where(User.student_no == options.account))
            if user is None:
                raise SystemExit("账号不存在")
            scope = allowed_scope(db, user)
        # 不套用阈值，便于看到完整的分数分布
        hits = search(db, scope, options.question, options.club, top_k=options.top)
    print(f"权限：{'账号 ' + options.account if options.account else '仅公开资料'}")
    print(f"当前配置：KB_MIN_SCORE={min_score:g}，KB_TOP_K={top_k}")
    if not hits:
        print("没有命中任何片段")
        return
    if all(hit.score == 0 for hit in hits):
        print("全文检索无结果，以下为整句匹配（LIKE）退化结果，不受 KB_MIN_SCORE 限制")
    else:
        kept = sum(hit.score > min_score for hit in hits)
        print(f"分数大于当前阈值的片段：{kept} 个，实际送入模型前 {min(kept, top_k)} 个")
    print("序号  分数      文档标题")
    for number, hit in enumerate(hits, 1):
        print(f"{number:<4}  {hit.score:<8.4f}  {hit.title}")


def main() -> None:
    options = parse()
    settings = Settings()
    print(f"数据库：{check_database(settings.database_url)}")
    sessions = session_factory(settings)
    try:
        report(sessions, options, settings.kb_min_score, settings.kb_top_k)
    except SQLAlchemyError as error:
        # 异常详情可能带有连接信息或查询参数
        raise SystemExit(f"数据库查询失败：{type(error).__name__}") from None
    finally:
        sessions.kw["bind"].dispose()


if __name__ == "__main__":
    main()
