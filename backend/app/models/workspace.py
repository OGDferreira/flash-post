import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.models import Base


class Workspace(Base):
    __tablename__ = "workspaces"
    __table_args__ = (
        CheckConstraint("status IN ('ACTIVE', 'SUSPENDED')", name="ck_workspaces_status"),
        Index("uq_workspaces_slug_lower", func.lower(text("slug")), unique=True),
        Index("ix_workspaces_owner_id", "owner_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(180), nullable=False)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE", server_default="ACTIVE")
    sharkbot_webhook_token: Mapped[str | None] = mapped_column(
        String(128), unique=True, index=True
    )
    # PIX gateway of this operation's bots.
    payment_gateway: Mapped[str] = mapped_column(String(16), nullable=False, default="smokepay", server_default="smokepay")
    # SnakePay account (Conta → Split) that receives this operation's share of SnakePay sales.
    snakepay_recipient_id: Mapped[str | None] = mapped_column(String(64))
    snakepay_api_key_encrypted: Mapped[str | None] = mapped_column(String(1024))
    snakepay_webhook_secret_encrypted: Mapped[str | None] = mapped_column(String(1024))
    # Signs this account's SnakePay Cash Out requests (withdrawals); encrypted, never sent back.
    snakepay_cashout_secret_encrypted: Mapped[str | None] = mapped_column(String(1024))
    daily_withdrawal_goal: Mapped[Decimal] = mapped_column(
        "smokepay_daily_goal",
        Numeric(12, 2), nullable=False, default=Decimal("0.00"), server_default="0"
    )
    # Optional Telegram alert channel: when a conta goes offline the owner gets a DM here
    # (in addition to the in-app notice). bot = which connected bot sends; chat = where to.
    alerts_telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger)
    alerts_telegram_bot_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tg_bots.id", ondelete="SET NULL")
    )
    # When True, suppress all "conta desconectada" in-app + push + Telegram notifications.
    mute_disconnect_notifications: Mapped[bool] = mapped_column(
        default=False, server_default="false", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class WorkspaceMember(Base):
    __tablename__ = "workspace_members"
    __table_args__ = (
        CheckConstraint(
            "role IN ('OWNER', 'COLLABORATOR')",
            name="ck_workspace_members_role",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'INVITED', 'SUSPENDED')",
            name="ck_workspace_members_status",
        ),
        UniqueConstraint("workspace_id", "user_id", name="uq_workspace_members_workspace_user"),
        Index("ix_workspace_members_user_status", "user_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE", server_default="ACTIVE")
    rate_per_connection: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=0, server_default="0"
    )
    daily_connection_goal: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    monthly_connection_goal: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    monthly_bonus: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=0, server_default="0"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
