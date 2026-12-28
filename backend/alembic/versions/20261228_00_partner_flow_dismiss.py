"""partner can dismiss a shared flow from their panel

Revision ID: 20261228_00
Revises: 20261227_00_restore_tg_messages
Create Date: 2026-12-28
"""

from alembic import op
import sqlalchemy as sa

revision = "20261228_00"
down_revision = "20261227_00_restore_tg_messages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tg_flow_shares",
        sa.Column("partner_dismissed", sa.Boolean(), nullable=False, server_default="false"),
    )


def downgrade() -> None:
    op.drop_column("tg_flow_shares", "partner_dismissed")
