"""bot_partner commission cycle rule — a cada X vendas, Y vão para o dono

Revision ID: 20261129_02
Revises: 20261129_01
Create Date: 2026-11-29 15:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261129_02"
down_revision: Union[str, None] = "20261129_01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Commission cycle rule on the partnership: every X sales, Y go fully to the owner.
    op.add_column("bot_partners", sa.Column("commission_cycle_every", sa.Integer(), nullable=True))
    op.add_column("bot_partners", sa.Column("commission_cycle_owner_takes", sa.Integer(), nullable=True))
    # Flag on each sale row: True when this sale was taken by the owner due to the cycle rule.
    op.add_column(
        "bot_partner_sales",
        sa.Column("is_cycle_owner_sale", sa.Boolean(), nullable=False, server_default="false"),
    )


def downgrade() -> None:
    op.drop_column("bot_partner_sales", "is_cycle_owner_sale")
    op.drop_column("bot_partners", "commission_cycle_owner_takes")
    op.drop_column("bot_partners", "commission_cycle_every")
