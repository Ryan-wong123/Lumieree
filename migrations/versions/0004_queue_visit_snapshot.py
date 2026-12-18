"""snapshot of a deleted visit's charges on completed front-desk entries

Revision ID: 0004_queue_snapshot
Revises: 0003_consultation_fee
Create Date: 2026-12-18 12:00:00.000000

Expand-only: adds a nullable column, so the previous release keeps working.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "0004_queue_snapshot"
down_revision = "0003_consultation_fee"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "front_desk_queue",
        sa.Column(
            "visit_snapshot",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=True,
        ),
    )


def downgrade():
    op.drop_column("front_desk_queue", "visit_snapshot")
