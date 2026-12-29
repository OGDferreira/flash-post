"""owner_takes_all_kinds — per-offer-kind 100% routing on tg_flow_shares

Revision ID: 20261204_00
Revises: 20261129_03
Create Date: 2026-12-04 12:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261204_00"
down_revision: Union[str, None] = "20261129_03"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "tg_flow_shares",
        sa.Column("owner_takes_all_kinds", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("tg_flow_shares", "owner_takes_all_kinds")
