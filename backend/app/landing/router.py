import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import DbSession, SuperAdminUser, require_csrf
from app.instagram.storage import SupabaseStorageError, get_storage
from app.models import SystemSetting

router = APIRouter(tags=["landing"])

LANDING_CONFIG_KEY = "landing_page_config"
_ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"}
_MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB

_DEFAULT_CONFIG: dict[str, Any] = {
    "bg_image": "",
    "plan_mensal_image": "",
    "plan_premium_image": "",
    "plan_vip_image": "",
    "plan_mensal_checkout": "",
    "plan_premium_checkout": "",
    "plan_vip_checkout": "",
}


async def _get_config(db: AsyncSession) -> dict[str, Any]:
    row = await db.get(SystemSetting, LANDING_CONFIG_KEY)
    if row is None:
        return _DEFAULT_CONFIG.copy()
    return {**_DEFAULT_CONFIG, **row.value}


class LandingConfigUpdate(BaseModel):
    bg_image: str = ""
    plan_mensal_image: str = ""
    plan_premium_image: str = ""
    plan_vip_image: str = ""
    plan_mensal_checkout: str = ""
    plan_premium_checkout: str = ""
    plan_vip_checkout: str = ""


@router.get("/api/landing/config")
async def get_landing_config(db: DbSession) -> dict[str, Any]:
    return await _get_config(db)


@router.put("/api/admin/landing/config", dependencies=[Depends(require_csrf)])
async def update_landing_config(payload: LandingConfigUpdate, admin: SuperAdminUser, db: DbSession) -> dict[str, Any]:
    value = payload.model_dump()
    row = await db.get(SystemSetting, LANDING_CONFIG_KEY)
    if row is None:
        db.add(SystemSetting(key=LANDING_CONFIG_KEY, value=value, updated_by_user_id=admin.id))
    else:
        row.value = value
        row.updated_by_user_id = admin.id
    await db.commit()
    return value


@router.post("/api/admin/landing/upload-image", dependencies=[Depends(require_csrf)])
async def upload_landing_image(_admin: SuperAdminUser, file: UploadFile) -> dict[str, str]:
    content_type = file.content_type or ""
    if content_type not in _ALLOWED_IMAGE_TYPES:
        raise HTTPException(status_code=415, detail="Tipo de arquivo não suportado. Use JPEG, PNG, WebP ou GIF.")

    data = await file.read(_MAX_IMAGE_BYTES + 1)
    if len(data) > _MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Imagem muito grande. Máximo 10 MB.")

    ext = content_type.split("/")[-1].replace("jpeg", "jpg")
    storage_path = f"landing/{uuid.uuid4().hex}.{ext}"

    try:
        storage = get_storage()
        await storage.upload(storage_path, data, content_type, upsert=True)
        url = await storage.create_signed_url(storage_path)
    except SupabaseStorageError as exc:
        raise HTTPException(status_code=502, detail=f"Falha no upload: {exc}") from exc

    return {"url": url}
