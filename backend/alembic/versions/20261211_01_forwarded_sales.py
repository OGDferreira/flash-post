"""forwarded_sales: owner distributes a hidden sale to a sócio.

Creates the forwarded_sales table. Additive — no existing data touched.

Revision ID: 20261211_01
Revises: 20261211_00
Create Date: 2026-12-11 17:30:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PG_UUID


revision: str = "20261211_01"
down_revision: Union[str, None] = "20261211_00"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "forwarded_sales",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column("source_order_id", PG_UUID(as_uuid=True), sa.ForeignKey("tg_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_workspace_id", PG_UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_user_id", PG_UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("chief_user_id", PG_UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("affiliate_net", sa.Numeric(12, 2), nullable=False),
        sa.Column("chief_commission", sa.Numeric(12, 2), nullable=False),
        sa.Column("affiliate_percent", sa.Numeric(5, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("source_order_id", name="uq_forwarded_sales_source_order"),
    )
    op.create_index("ix_forwarded_sales_target_workspace", "forwarded_sales", ["target_workspace_id", "created_at"])
    op.create_index("ix_forwarded_sales_chief", "forwarded_sales", ["chief_user_id"])


def downgrade() -> None:
    op.drop_index("ix_forwarded_sales_chief", table_name="forwarded_sales")
    op.drop_index("ix_forwarded_sales_target_workspace", table_name="forwarded_sales")
    op.drop_table("forwarded_sales")
