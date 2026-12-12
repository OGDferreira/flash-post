"""Instagram connection links — public shareable links to connect IG accounts without FlashPost login.

Revision ID: 20261129_01
Revises: 20261128_00
Create Date: 2026-11-29 01:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261129_01"
down_revision: Union[str, None] = "20261128_00"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "instagram_connection_links",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("token", sa.String(32), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("app_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("use_platform", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("label", sa.String(120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "used_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["app_id"], ["instagram_meta_apps.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_instagram_connection_links_token",
        "instagram_connection_links",
        ["token"],
        unique=True,
    )
    op.create_index(
        "ix_instagram_connection_links_workspace_id",
        "instagram_connection_links",
        ["workspace_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_instagram_connection_links_workspace_id", table_name="instagram_connection_links")
    op.drop_index("ix_instagram_connection_links_token", table_name="instagram_connection_links")
    op.drop_table("instagram_connection_links")
