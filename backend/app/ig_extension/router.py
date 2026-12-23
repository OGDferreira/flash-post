"""IG Extension — per-workspace config and license gate for the FlashPost Chrome extension."""

import io
import uuid
import zipfile
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import DbSession, OwnerAccess, require_csrf
from app.core.database import get_db
from app.models import IgExtensionConfig, PlatformSubscription, Workspace
from app.subscriptions.service import is_active as sub_is_active

_EXTENSION_ZIP = Path(__file__).parent.parent.parent.parent / "extensions" / "flashpost-ig-extension.zip"

router = APIRouter(prefix="/api/ig-extension", tags=["IG Extension"])

# ─── Schemas ───────────────────────────────────────────────────────────────────


class ConfigPayload(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    username: str | None = Field(default=None, max_length=100)
    bio: str | None = Field(default=None, max_length=500)
    profile_photo_url: str | None = Field(default=None, max_length=2048)
    story_photo_url: str | None = Field(default=None, max_length=2048)
    link_url: str | None = Field(default=None, max_length=2048)
    sticker_text: str | None = Field(default=None, max_length=200)
    highlight_title: str | None = Field(default=None, max_length=100)
    sticker_size: float | None = Field(default=None, ge=0.1, le=1.0)
    sticker_x: float | None = Field(default=None, ge=0.0, le=1.0)
    sticker_y: float | None = Field(default=None, ge=0.0, le=1.0)
    sticker_rotation: float | None = Field(default=None, ge=-3.15, le=3.15)


class ConfigResponse(BaseModel):
    full_name: str | None
    username: str | None
    bio: str | None
    profile_photo_url: str | None
    story_photo_url: str | None
    link_url: str | None
    sticker_text: str | None
    highlight_title: str | None
    sticker_size: float | None
    sticker_x: float | None
    sticker_y: float | None
    sticker_rotation: float | None
    updated_at: datetime


# ─── Helpers ───────────────────────────────────────────────────────────────────


def _config_response(item: IgExtensionConfig) -> ConfigResponse:
    return ConfigResponse(
        full_name=item.full_name,
        username=item.username,
        bio=item.bio,
        profile_photo_url=item.profile_photo_url,
        story_photo_url=item.story_photo_url,
        link_url=item.link_url,
        sticker_text=item.sticker_text,
        highlight_title=item.highlight_title,
        sticker_size=item.sticker_size,
        sticker_x=item.sticker_x,
        sticker_y=item.sticker_y,
        sticker_rotation=item.sticker_rotation,
        updated_at=item.updated_at,
    )


def _build_ext_zip(workspace_id: uuid.UUID, item: IgExtensionConfig | None) -> io.BytesIO:
    """Generate a customised extension ZIP for this workspace."""
    if not _EXTENSION_ZIP.is_file():
        raise HTTPException(status_code=404, detail="Arquivo de extensão não encontrado.")

    wid_str = str(workspace_id)
    persona = (item.full_name or "Alice").strip() if item else "Alice"
    link = (item.link_url or "").strip() if item else ""

    buf = io.BytesIO()
    with zipfile.ZipFile(_EXTENSION_ZIP, "r") as src, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            try:
                text = data.decode("utf-8")
                # Inject workspace ID (placeholder in background-entry.js)
                text = text.replace("__FLASHPOST_WID__", wid_str)
                # Replace persona name (visible label "Alice" → user's name)
                if persona != "Alice":
                    text = text.replace("Painel Alice", f"Painel {persona}")
                    text = text.replace("'Alice🌸'", f"'{persona}🌸'")
                    text = text.replace('"Alice🌸"', f'"{persona}🌸"')
                # Replace preset Telegram link if user configured one
                if link:
                    text = text.replace(
                        "https://t.me/alicemont_bot?start=init",
                        link,
                    )
                data = text.encode("utf-8")
            except (UnicodeDecodeError, ValueError):
                pass  # binary file (images, etc.) — keep as-is
            dst.writestr(info, data)

    buf.seek(0)
    return buf


async def _get_or_create(db: AsyncSession, workspace_id: uuid.UUID) -> IgExtensionConfig:
    item = await db.scalar(
        select(IgExtensionConfig).where(IgExtensionConfig.workspace_id == workspace_id)
    )
    if item is None:
        item = IgExtensionConfig(workspace_id=workspace_id)
        db.add(item)
        await db.flush()
    return item


# ─── Platform routes (session auth) ────────────────────────────────────────────


@router.get("", response_model=ConfigResponse)
async def get_config_platform(access: OwnerAccess, db: DbSession) -> ConfigResponse:
    item = await _get_or_create(db, access.workspace.id)
    await db.commit()
    return _config_response(item)


@router.put(
    "",
    response_model=ConfigResponse,
    dependencies=[Depends(require_csrf)],
)
async def put_config_platform(
    payload: ConfigPayload, access: OwnerAccess, db: DbSession
) -> ConfigResponse:
    item = await _get_or_create(db, access.workspace.id)
    item.full_name = (payload.full_name or "").strip() or None
    item.username = (payload.username or "").strip() or None
    item.bio = (payload.bio or "").strip() or None
    item.profile_photo_url = (payload.profile_photo_url or "").strip() or None
    item.story_photo_url = (payload.story_photo_url or "").strip() or None
    item.link_url = (payload.link_url or "").strip() or None
    item.sticker_text = (payload.sticker_text or "").strip() or None
    item.highlight_title = (payload.highlight_title or "").strip() or None
    item.sticker_size = payload.sticker_size
    item.sticker_x = payload.sticker_x
    item.sticker_y = payload.sticker_y
    item.sticker_rotation = payload.sticker_rotation
    await db.commit()
    await db.refresh(item)
    return _config_response(item)


@router.get("/download")
async def download_extension(access: OwnerAccess, db: DbSession) -> StreamingResponse:
    """Generate and return a customised extension ZIP tied to this workspace."""
    item = await _get_or_create(db, access.workspace.id)
    await db.commit()
    buf = _build_ext_zip(access.workspace.id, item)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="flashpost-ig-extension.zip"'},
    )


# ─── Public extension-facing route ─────────────────────────────────────────────


@router.get("/validate")
async def validate_license(wid: str, db: AsyncSession = Depends(get_db)) -> dict:
    """Called by the installed extension on startup to verify the account is active."""
    try:
        workspace_id = uuid.UUID(wid)
    except (ValueError, AttributeError):
        return {"active": False}

    ws = await db.scalar(select(Workspace).where(Workspace.id == workspace_id))
    if ws is None or ws.status != "ACTIVE":
        return {"active": False}

    # Super admin workspaces are always active
    from app.models import User
    from app.core.security import PlatformRole
    owner = await db.scalar(select(User).where(User.id == ws.owner_id))
    if owner and owner.platform_role == PlatformRole.SUPER_ADMIN.value:
        item = await db.scalar(
            select(IgExtensionConfig).where(IgExtensionConfig.workspace_id == workspace_id)
        )
        return {"active": True, "config": _ext_config_dict(item)}

    # Check subscription
    sub = await db.scalar(
        select(PlatformSubscription).where(PlatformSubscription.user_id == ws.owner_id)
    )
    if sub is None or not sub_is_active(sub):
        return {"active": False}

    item = await db.scalar(
        select(IgExtensionConfig).where(IgExtensionConfig.workspace_id == workspace_id)
    )
    return {"active": True, "config": _ext_config_dict(item)}


def _ext_config_dict(item: IgExtensionConfig | None) -> dict:
    if item is None:
        return {}
    return {
        "full_name": item.full_name,
        "username": item.username,
        "bio": item.bio,
        "profile_photo_url": item.profile_photo_url,
        "story_photo_url": item.story_photo_url,
        "link_url": item.link_url,
        "sticker_text": item.sticker_text,
        "highlight_title": item.highlight_title,
        "sticker_size": item.sticker_size,
        "sticker_x": item.sticker_x,
        "sticker_y": item.sticker_y,
        "sticker_rotation": item.sticker_rotation,
    }
