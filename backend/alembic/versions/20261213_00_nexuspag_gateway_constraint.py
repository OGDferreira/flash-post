"""nexuspag_gateway_constraint: add nexuspag to tg_gateway_settings CHECK constraint.

Revision ID: 20261213_00
Revises: 20261212_00
Create Date: 2026-12-13 03:00:00
"""
from typing import Sequence, Union

from alembic import op


revision: str = "20261213_00"
down_revision: Union[str, None] = "20261212_00"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("ck_tg_gateway_settings_gateway", "tg_gateway_settings", type_="check")
    op.create_check_constraint(
        "ck_tg_gateway_settings_gateway",
        "tg_gateway_settings",
        "gateway IN ('smokepay', 'snakepay', 'atenaspay', 'stripe', 'nexuspag')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_tg_gateway_settings_gateway", "tg_gateway_settings", type_="check")
    op.create_check_constraint(
        "ck_tg_gateway_settings_gateway",
        "tg_gateway_settings",
        "gateway IN ('smokepay', 'snakepay', 'atenaspay', 'stripe')",
    )
