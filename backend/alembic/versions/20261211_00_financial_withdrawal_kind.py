"""Add kind column to financial_withdrawals (withdrawal vs payment).

Additive only: a nullable short text defaulting to 'withdrawal' for existing rows.

Revision ID: 20261211_00
Revises: 20261209_00
Create Date: 2026-12-11 01:30:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261211_00"
down_revision: Union[str, None] = "20261209_00"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "financial_withdrawals",
        sa.Column("kind", sa.String(length=16), nullable=True, server_default="withdrawal"),
    )


def downgrade() -> None:
    op.drop_column("financial_withdrawals", "kind")
