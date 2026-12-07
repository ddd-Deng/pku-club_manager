"""AI 迁移：升降级、中文全文索引与每日额度。"""

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select, text
from sqlalchemy.dialects.mysql import match

from app.config import BACKEND_DIR
from app.models import Base, KbChunk, KbDocument

pytestmark = pytest.mark.mysql
TABLES = {
    "kb_documents",
    "kb_chunks",
    "ai_conversations",
    "ai_messages",
    "ai_audit_logs",
    "ai_daily_usage",
}


def test_downgrade_and_upgrade(sessions):
    engine = sessions.kw["bind"]
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = engine.url.render_as_string(hide_password=False)
    try:
        command.downgrade(config, "0003")
        assert not TABLES & set(inspect(engine).get_table_names())
        with sessions() as db:
            assert db.scalar(text("SELECT COUNT(*) FROM users")) == 3
    finally:
        command.upgrade(config, "head")
    assert TABLES <= set(inspect(engine).get_table_names())


def test_ngram_fulltext_matches_chinese(sessions):
    with sessions() as db:
        ddl = db.execute(text("SHOW CREATE TABLE kb_chunks")).one()[1]
    assert "FULLTEXT KEY `ft_kb_chunks_content`" in ddl and "WITH PARSER `ngram`" in ddl
    with sessions.begin() as db:
        db.add(
            KbDocument(
                id="kb-ft",
                club_id="c-1",
                title="演示.txt",
                filename="演示.txt",
                size=1,
                visibility="public",
                uploaded_by="u-admin",
            )
        )
        db.flush()
        db.add(
            KbChunk(
                document_id="kb-ft",
                club_id="c-1",
                visibility="public",
                chunk_index=0,
                content="社团例会每周三晚上举行",
            )
        )
    with sessions() as db:
        found = db.scalars(
            select(KbChunk.document_id).where(match(KbChunk.content, against="例会时间"))
        ).all()
    assert found == ["kb-ft"]


def test_models_match_migration(sessions):
    def only_ai(obj, name, type_, reflected, compare_to):
        table = name if type_ == "table" else obj.table.name
        return table in TABLES

    with sessions.kw["bind"].connect() as connection:
        context = MigrationContext.configure(connection, opts={"include_object": only_ai})
        assert compare_metadata(context, Base.metadata) == []
