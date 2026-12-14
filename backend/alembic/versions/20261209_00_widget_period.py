"""Widget period preference saved on the account (Hoje / 7 dias / 30 dias / Este mês).

Additive only: a nullable short text on ``users``.

Revision ID: 20261209_00
Revises: 20261206_01
Create Date: 2026-12-09 03:20:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261209_00"
down_revision: Union[str, None] = "20261206_01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("widget_period", sa.String(length=16), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "widget_period")
