"""Store each account's daily AI model usage."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_daily_usage",
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("used_count", sa.Integer(), server_default="0", nullable=False),
        sa.CheckConstraint("used_count >= 0", name="ck_ai_daily_usage_used_count"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("usage_date", "user_id"),
        mysql_charset="utf8mb4",
        mysql_engine="InnoDB",
    )
    op.create_index("ix_ai_daily_usage_user_id", "ai_daily_usage", ["user_id"])


def downgrade():
    op.drop_table("ai_daily_usage")
