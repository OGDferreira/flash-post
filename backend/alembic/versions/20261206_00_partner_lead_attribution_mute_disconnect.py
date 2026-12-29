"""bot_partner_sales.attribution_kind, workspaces.mute_disconnect_notifications

Revision ID: 20261206_00
Revises: 20261204_01
Create Date: 2026-12-06 01:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261206_00"
down_revision: Union[str, None] = "20261204_01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "bot_partner_sales",
        sa.Column("attribution_kind", sa.String(20), nullable=True),
    )
    op.add_column(
        "workspaces",
        sa.Column(
            "mute_disconnect_notifications",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
    )


def downgrade() -> None:
    op.drop_column("workspaces", "mute_disconnect_notifications")
    op.drop_column("bot_partner_sales", "attribution_kind")
