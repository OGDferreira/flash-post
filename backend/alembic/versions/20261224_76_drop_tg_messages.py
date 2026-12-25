"""Drop tg_messages table (live-chat feature removed; table has no ORM model and is not read anywhere).

Revision ID: 20261224_76
Revises: 20261108_75
Create Date: 2026-12-24 18:00:00
"""
from typing import Sequence, Union

from alembic import op


revision: str = "20261224_76"
down_revision: Union[str, None] = "20261223_00"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("DROP TABLE IF EXISTS tg_messages CASCADE")


def downgrade() -> None:
    # tg_messages was a dead table with no ORM model; not restored on downgrade
    pass
