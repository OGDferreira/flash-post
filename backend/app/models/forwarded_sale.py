"""A sale the funnel owner forwarded manually to one of their sócios."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Numeric, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.models import Base


class ForwardedSale(Base):
    __tablename__ = "forwarded_sales"
    __table_args__ = (
        UniqueConstraint("source_order_id", name="uq_forwarded_sales_source_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tg_orders.id", ondelete="CASCADE"), nullable=False
    )
    # The sócio who receives this sale.
    target_workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    target_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    # The dono who forwarded it.
    chief_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)         # gross sale amount
    affiliate_net: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)  # sócio earns this
    chief_commission: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)  # dono keeps this
    affiliate_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    # Moment of forwarding — this is what the sócio sees as the sale's timestamp.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
