"""IG Extension — per-workspace config and license gate for the FlashPost Chrome extension."""

import io
import mimetypes
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import DbSession, OwnerAccess, require_csrf
from app.core.database import get_db
from app.instagram.storage import SupabaseStorage, SupabaseStorageError
from app.models import IgExtensionConfig, PlatformSubscription, Workspace
from app.subscriptions.service import is_active as sub_is_active

_PHOTO_MAX_BYTES = 10 * 1024 * 1024  # 10 MB
_SIGNED_TTL = 365 * 24 * 60 * 60    # 1 year

_EXTENSION_ZIP = Path(__file__).parent.parent.parent.parent / "extensions" / "flashpost-ig-extension.zip"

router = APIRouter(prefix="/api/ig-extension", tags=["IG Extension"])

# ─── Schemas ───────────────────────────────────────────────────────────────────


class ConfigPayload(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    username: str | None = Field(default=None, max_length=100)
    bio: str | None = Field(default=None, max_length=500)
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


async def _resolve_photo_url(path_or_url: str | None) -> str | None:
    """Return a usable URL: generate signed URL for storage paths, pass through http URLs."""
    if not path_or_url:
        return None
    if path_or_url.startswith("ig-extension/"):
        try:
            store = SupabaseStorage.from_settings()
            return await store.create_signed_url(path_or_url)
        except Exception:
            return None
    return path_or_url


async def _config_response(item: IgExtensionConfig) -> ConfigResponse:
    return ConfigResponse(
        full_name=item.full_name,
        username=item.username,
        bio=item.bio,
        profile_photo_url=await _resolve_photo_url(item.profile_photo_url),
        story_photo_url=await _resolve_photo_url(item.story_photo_url),
        link_url=item.link_url,
        sticker_text=item.sticker_text,
        highlight_title=item.highlight_title,
        sticker_size=item.sticker_size,
        sticker_x=item.sticker_x,
        sticker_y=item.sticker_y,
        sticker_rotation=item.sticker_rotation,
        updated_at=item.updated_at,
    )


async def _fetch_storage_image(storage_path: str) -> bytes | None:
    """Download image bytes from Supabase storage using the service role key."""
    try:
        store = SupabaseStorage.from_settings()
        return await store.download(storage_path)
    except Exception:
        return None


async def _build_ext_zip(workspace_id: uuid.UUID, item: IgExtensionConfig | None) -> io.BytesIO:
    """Generate a customised extension ZIP for this workspace."""
    if not _EXTENSION_ZIP.is_file():
        raise HTTPException(status_code=404, detail="Arquivo de extensão não encontrado.")

    wid_str = str(workspace_id)
    persona = (item.full_name or "Alice").strip() if item else "Alice"
    link = (item.link_url or "").strip() if item else ""

    # Pre-fetch custom images if configured (storage paths stored in URL fields)
    profile_bytes: bytes | None = None
    story_bytes: bytes | None = None
    if item:
        if item.profile_photo_url and item.profile_photo_url.startswith("ig-extension/"):
            profile_bytes = await _fetch_storage_image(item.profile_photo_url)
        if item.story_photo_url and item.story_photo_url.startswith("ig-extension/"):
            story_bytes = await _fetch_storage_image(item.story_photo_url)

    buf = io.BytesIO()
    with zipfile.ZipFile(_EXTENSION_ZIP, "r") as src, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            # Replace bundled images with user-uploaded ones
            if profile_bytes and info.filename == "perfil-padrao.jpg":
                dst.writestr(info, profile_bytes)
                continue
            if story_bytes and info.filename == "story-pronto.jpg":
                dst.writestr(info, story_bytes)
                continue
            try:
                text = data.decode("utf-8")
                text = text.replace("__FLASHPOST_WID__", wid_str)
                if persona != "Alice":
                    text = text.replace("Painel Alice", f"Painel {persona}")
                    text = text.replace("'Alice🌸'", f"'{persona}🌸'")
                    text = text.replace('"Alice🌸"', f'"{persona}🌸"')
                if link:
                    text = text.replace("https://t.me/alicemont_bot?start=init", link)
                data = text.encode("utf-8")
            except (UnicodeDecodeError, ValueError):
                pass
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
    return await _config_response(item)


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
    item.link_url = (payload.link_url or "").strip() or None
    item.sticker_text = (payload.sticker_text or "").strip() or None
    item.highlight_title = (payload.highlight_title or "").strip() or None
    item.sticker_size = payload.sticker_size
    item.sticker_x = payload.sticker_x
    item.sticker_y = payload.sticker_y
    item.sticker_rotation = payload.sticker_rotation
    await db.commit()
    await db.refresh(item)
    return await _config_response(item)


@router.get("/download")
async def download_extension(access: OwnerAccess, db: DbSession) -> StreamingResponse:
    """Generate and return a customised extension ZIP tied to this workspace."""
    item = await _get_or_create(db, access.workspace.id)
    await db.commit()
    buf = await _build_ext_zip(access.workspace.id, item)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="flashpost-ig-extension.zip"'},
    )


@router.post(
    "/upload-photo",
    response_model=dict,
    dependencies=[Depends(require_csrf)],
)
async def upload_extension_photo(
    photo_type: Literal["profile", "story"],
    file: UploadFile,
    access: OwnerAccess,
    db: DbSession,
) -> dict:
    """Upload a profile or story photo; stores it in Supabase and saves the path to config."""
    if file.content_type not in ("image/jpeg", "image/png", "image/webp"):
        raise HTTPException(status_code=422, detail="Envie uma imagem JPEG, PNG ou WebP.")
    content = await file.read()
    if len(content) > _PHOTO_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Imagem deve ter no máximo 10 MB.")

    ext = mimetypes.guess_extension(file.content_type or "image/jpeg") or ".jpg"
    ext = ext.replace(".jpe", ".jpg")
    storage_path = f"ig-extension/{access.workspace.id}/{photo_type}{ext}"

    try:
        store = SupabaseStorage.from_settings()
        await store.upload(storage_path, content, file.content_type or "image/jpeg", upsert=True)
    except SupabaseStorageError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    item = await _get_or_create(db, access.workspace.id)
    if photo_type == "profile":
        item.profile_photo_url = storage_path
    else:
        item.story_photo_url = storage_path
    await db.commit()

    # Return a signed URL for immediate preview in the frontend
    try:
        signed = await store.create_signed_url(storage_path)
    except SupabaseStorageError:
        signed = None

    return {"ok": True, "preview_url": signed, "storage_path": storage_path}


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
