"""Store private search history by account and keyword."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME, VARCHAR

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "search_history",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("keyword", VARCHAR(200, collation="utf8mb4_bin"), nullable=False),
        sa.Column("searched_at", DATETIME(fsp=6), nullable=False),
        sa.UniqueConstraint("user_id", "keyword", name="uq_search_history_user_keyword"),
        mysql_charset="utf8mb4",
        mysql_engine="InnoDB",
    )


def downgrade():
    op.drop_table("search_history")
