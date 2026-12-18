"""consultation fee on visits

Revision ID: 0003_consultation_fee
Revises: 0002_mfa_audit
Create Date: 2026-12-18 10:00:00.000000

Expand-only: adds a defaulted column, so the previous release keeps working.
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "0003_consultation_fee"
down_revision = "0002_mfa_audit"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "visits",
        sa.Column("consultation_fee", sa.Numeric(10, 2), server_default="0", nullable=False),
    )


def downgrade():
    op.drop_column("visits", "consultation_fee")
