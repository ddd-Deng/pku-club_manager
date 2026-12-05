"""Club knowledge base, AI conversations and AI audit log tables."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

MYSQL = {"mysql_charset": "utf8mb4", "mysql_engine": "InnoDB"}
VISIBILITY = "visibility IN ('public','member','officer','manager')"


def record_columns():
    return (
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def upgrade():
    op.create_table(
        "kb_documents",
        sa.Column("club_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("visibility", sa.String(length=20), nullable=False),
        sa.Column("uploaded_by", sa.String(length=36), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        *record_columns(),
        sa.CheckConstraint(VISIBILITY, name="ck_kb_documents_visibility"),
        sa.ForeignKeyConstraint(["club_id"], ["clubs.id"]),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"]),
        **MYSQL,
    )
    op.create_index("ix_kb_documents_club_id", "kb_documents", ["club_id"])

    op.create_table(
        "kb_chunks",
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=36), nullable=False),
        sa.Column("visibility", sa.String(length=20), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        *record_columns(),
        sa.CheckConstraint(VISIBILITY, name="ck_kb_chunks_visibility"),
        sa.ForeignKeyConstraint(["document_id"], ["kb_documents.id"]),
        sa.ForeignKeyConstraint(["club_id"], ["clubs.id"]),
        **MYSQL,
    )
    op.create_index("ix_kb_chunks_document_id", "kb_chunks", ["document_id"])
    op.create_index("ix_kb_chunks_club_id", "kb_chunks", ["club_id"])
    # ngram 解析器用于中文分词
    op.create_index(
        "ft_kb_chunks_content",
        "kb_chunks",
        ["content"],
        mysql_prefix="FULLTEXT",
        mysql_with_parser="ngram",
    )

    op.create_table(
        "ai_conversations",
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=36), nullable=True),
        sa.Column("title", sa.String(length=100), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        *record_columns(),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["club_id"], ["clubs.id"]),
        **MYSQL,
    )
    op.create_index("ix_ai_conversations_user_id", "ai_conversations", ["user_id"])

    op.create_table(
        "ai_messages",
        sa.Column("conversation_id", sa.String(length=36), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("references", sa.JSON(), nullable=False),
        *record_columns(),
        sa.CheckConstraint("role IN ('user','assistant')", name="ck_ai_messages_role"),
        sa.UniqueConstraint("conversation_id", "seq", name="uq_ai_messages_conversation_seq"),
        sa.ForeignKeyConstraint(["conversation_id"], ["ai_conversations.id"]),
        **MYSQL,
    )
    op.create_index("ix_ai_messages_conversation_id", "ai_messages", ["conversation_id"])

    op.create_table(
        "ai_audit_logs",
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=36), nullable=True),
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("error_code", sa.Integer(), nullable=True),
        sa.Column("hit_count", sa.Integer(), nullable=False),
        sa.Column("ref_doc_ids", sa.JSON(), nullable=False),
        sa.Column("question_length", sa.Integer(), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        *record_columns(),
        sa.CheckConstraint(
            "action IN ('chat','search','kb_upload','kb_delete','conversation_delete')",
            name="ck_ai_audit_logs_action",
        ),
        sa.CheckConstraint(
            "status IN ('ok','no_hit','denied','error')", name="ck_ai_audit_logs_status"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        **MYSQL,
    )
    op.create_index("ix_ai_audit_logs_user_id", "ai_audit_logs", ["user_id"])
    op.create_index("ix_ai_audit_logs_club_id", "ai_audit_logs", ["club_id"])
    op.create_index("ix_ai_audit_logs_created_at", "ai_audit_logs", ["created_at"])


def downgrade():
    # Dependent tables first; MySQL removes indexes and foreign keys with each table.
    op.drop_table("ai_audit_logs")
    op.drop_table("ai_messages")
    op.drop_table("ai_conversations")
    op.drop_table("kb_chunks")
    op.drop_table("kb_documents")
