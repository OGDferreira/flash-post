"""Restore tg_messages table that was incorrectly dropped in 20261224_76.

The drop migration comment said "no ORM model and is not read anywhere" but
TgMessage is actively used for live-chat (Conversas) in engine.py and router.py.

Revision ID: 20261227_00
Revises: 20261224_76
Create Date: 2026-12-27 01:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261227_00"
down_revision: Union[str, None] = "20261224_76"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "tg_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("bot_id", sa.Uuid(), nullable=False),
        sa.Column("lead_id", sa.Uuid(), nullable=False),
        sa.Column("direction", sa.String(length=3), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("tg_file_id", sa.String(length=256), nullable=True),
        sa.Column("media_id", sa.Uuid(), nullable=True),
        sa.Column("sent_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bot_id"], ["tg_bots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["lead_id"], ["tg_leads.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["media_id"], ["tg_media.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["sent_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tg_messages_lead_created", "tg_messages", ["lead_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_tg_messages_lead_created", table_name="tg_messages")
    op.drop_table("tg_messages")
