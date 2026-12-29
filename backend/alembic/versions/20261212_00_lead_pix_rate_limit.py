"""lead_pix_rate_limit: last_pix_at timestamp on tg_leads for per-lead debounce.

Revision ID: 20261212_00
Revises: 20261211_01
Create Date: 2026-12-12 12:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261212_00"
down_revision: Union[str, None] = "20261211_01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tg_leads", sa.Column("last_pix_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("tg_leads", "last_pix_at")
