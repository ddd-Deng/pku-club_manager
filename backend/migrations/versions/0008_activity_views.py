"""Record one activity view per account and Beijing calendar day."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    # MySQL rounds DATETIME(0) up to the next second, briefly excluding a new signup.
    op.alter_column(
        "registrations",
        "created_at",
        existing_type=sa.DateTime(),
        type_=DATETIME(fsp=6),
        existing_nullable=False,
    )
    op.create_table(
        "activity_views",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("activity_id", sa.String(36), sa.ForeignKey("activities.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("view_date", sa.Date(), nullable=False),
        sa.Column("viewed_at", DATETIME(fsp=6), nullable=False),
        sa.Column("searched_at", DATETIME(fsp=6)),
        sa.UniqueConstraint("activity_id", "user_id", "view_date", name="uq_activity_view_day"),
        mysql_charset="utf8mb4",
        mysql_engine="InnoDB",
    )
    op.create_index(
        "ix_activity_views_time_activity", "activity_views", ["viewed_at", "activity_id"]
    )


def downgrade():
    op.drop_table("activity_views")
    op.alter_column(
        "registrations",
        "created_at",
        existing_type=DATETIME(fsp=6),
        type_=sa.DateTime(),
        existing_nullable=False,
    )
