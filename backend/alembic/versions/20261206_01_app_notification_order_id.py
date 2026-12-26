"""app_notifications.order_id — links a sale notice to its TgOrder

Revision ID: 20261206_01
Revises: 20261206_00
Create Date: 2026-12-06 04:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision: str = "20261206_01"
down_revision: Union[str, None] = "20261206_00"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "app_notifications",
        sa.Column("order_id", UUID(as_uuid=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("app_notifications", "order_id")
