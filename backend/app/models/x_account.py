import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.models import Base


class XAccount(Base):
    __tablename__ = "x_accounts"
    __table_args__ = (
        UniqueConstraint("workspace_id", "x_user_id", name="uq_x_accounts_workspace_user"),
        CheckConstraint(
            "status IN ('connected', 'disconnected', 'error')",
            name="ck_x_accounts_status",
        ),
        Index("ix_x_accounts_workspace_id", "workspace_id"),
        Index("ix_x_accounts_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    folder_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("x_profile_folders.id", ondelete="SET NULL")
    )
    connected_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    # X user fields
    x_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    profile_image_url: Mapped[str | None] = mapped_column(String(512))
    # Encrypted tokens (Fernet via MASTER_ENCRYPTION_KEY)
    encrypted_access_token: Mapped[str | None] = mapped_column(String(1024))
    encrypted_refresh_token: Mapped[str | None] = mapped_column(String(1024))
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Stats
    publication_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    last_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # State
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="connected", server_default=text("'connected'"))
    error_message: Mapped[str | None] = mapped_column(String(512))
    first_connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class XProfileFolder(Base):
    __tablename__ = "x_profile_folders"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="uq_x_profile_folders_workspace_name"),
        Index("ix_x_profile_folders_workspace_id", "workspace_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
