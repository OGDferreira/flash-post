"""add connection_kind and devil_account_id to instagram_accounts

Revision ID: 20261228_01
Revises: 20261228_00
Create Date: 2026-12-28
"""

from alembic import op
import sqlalchemy as sa

revision = "20261228_01"
down_revision = "20261228_00"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "instagram_accounts",
        sa.Column("connection_kind", sa.String(32), nullable=False, server_default="direct"),
    )
    op.add_column(
        "instagram_accounts",
        sa.Column("devil_account_id", sa.String(128), nullable=True),
    )
    op.create_index(
        "ix_instagram_accounts_devil_account_id",
        "instagram_accounts",
        ["workspace_id", "devil_account_id"],
        unique=True,
        postgresql_where=sa.text("devil_account_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_instagram_accounts_devil_account_id", table_name="instagram_accounts")
    op.drop_column("instagram_accounts", "devil_account_id")
    op.drop_column("instagram_accounts", "connection_kind")
