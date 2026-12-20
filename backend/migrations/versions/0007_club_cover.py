"""Add cover image column to clubs."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "clubs",
        sa.Column("cover", sa.String(2048), nullable=False, server_default=""),
    )


def downgrade():
    op.drop_column("clubs", "cover")
