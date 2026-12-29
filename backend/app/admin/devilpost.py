"""Admin endpoints for DevilPost integration config."""
import logging
import secrets
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, HttpUrl
from sqlalchemy import select

from app.auth.dependencies import DbSession, SuperAdminUser, require_csrf
from app.core.crypto import decrypt_value, encrypt_value
from app.models import SystemSetting

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin/devilpost", tags=["platform administration"])

_KEY_API_URL = "devilpost.api_url"
_KEY_API_KEY = "devilpost.api_key"
_KEY_WEBHOOK_SECRET = "devilpost.webhook_secret"
_KEY_ENABLED = "devilpost.enabled"
_KEY_FLASHPOST_API_KEY = "devilpost.flashpost_api_key"


class DevilPostConfig(BaseModel):
    enabled: bool
    api_url: str | None
    api_key_configured: bool
    webhook_secret_configured: bool
    # Credentials to share with the DevilPost partner
    flashpost_api_key: str | None
    flashpost_meta_app_id: str = "33d23935-822a-4241-84e2-55850fcbf307"
    flashpost_allowed_origins: str = "https://flashpost.tech"


class DevilPostConfigUpdate(BaseModel):
    enabled: bool
    api_url: Annotated[str, HttpUrl] | None = None
    api_key: str | None = None
    webhook_secret: str | None = None


class DevilPostTestResult(BaseModel):
    ok: bool
    detail: str


async def _get_setting(db: DbSession, key: str) -> SystemSetting | None:
    return await db.scalar(select(SystemSetting).where(SystemSetting.key == key))


async def _upsert(db: DbSession, key: str, value: object, admin_id) -> None:
    existing = await _get_setting(db, key)
    if existing is None:
        db.add(SystemSetting(key=key, value=value, updated_by_user_id=admin_id))
    else:
        existing.value = value
        existing.updated_by_user_id = admin_id


@router.get("", response_model=DevilPostConfig)
async def get_devilpost_config(admin: SuperAdminUser, db: DbSession) -> DevilPostConfig:
    enabled_row = await _get_setting(db, _KEY_ENABLED)
    api_url_row = await _get_setting(db, _KEY_API_URL)
    api_key_row = await _get_setting(db, _KEY_API_KEY)
    webhook_row = await _get_setting(db, _KEY_WEBHOOK_SECRET)
    flashpost_key_row = await _get_setting(db, _KEY_FLASHPOST_API_KEY)
    flashpost_api_key: str | None = None
    if flashpost_key_row and flashpost_key_row.value:
        try:
            flashpost_api_key = decrypt_value(str(flashpost_key_row.value))
        except (RuntimeError, ValueError):
            flashpost_api_key = None
    return DevilPostConfig(
        enabled=bool(enabled_row.value) if enabled_row else False,
        api_url=str(api_url_row.value) if api_url_row else None,
        api_key_configured=bool(api_key_row and api_key_row.value),
        webhook_secret_configured=bool(webhook_row and webhook_row.value),
        flashpost_api_key=flashpost_api_key,
    )


@router.put("", response_model=DevilPostConfig, dependencies=[Depends(require_csrf)])
async def update_devilpost_config(
    payload: DevilPostConfigUpdate,
    admin: SuperAdminUser,
    db: DbSession,
) -> DevilPostConfig:
    await _upsert(db, _KEY_ENABLED, payload.enabled, admin.id)
    if payload.api_url is not None:
        await _upsert(db, _KEY_API_URL, str(payload.api_url).rstrip("/"), admin.id)
    if payload.api_key is not None and payload.api_key.strip():
        try:
            encrypted = encrypt_value(payload.api_key.strip())
        except RuntimeError:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Secure credential storage is not configured.",
            ) from None
        await _upsert(db, _KEY_API_KEY, encrypted, admin.id)
    if payload.webhook_secret is not None and payload.webhook_secret.strip():
        try:
            encrypted_ws = encrypt_value(payload.webhook_secret.strip())
        except RuntimeError:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Secure credential storage is not configured.",
            ) from None
        await _upsert(db, _KEY_WEBHOOK_SECRET, encrypted_ws, admin.id)
    await db.commit()
    return await get_devilpost_config(admin, db)


@router.post("/generate-key", response_model=DevilPostConfig, dependencies=[Depends(require_csrf)])
async def generate_flashpost_api_key(admin: SuperAdminUser, db: DbSession) -> DevilPostConfig:
    new_key = secrets.token_hex(32)
    try:
        encrypted = encrypt_value(new_key)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Secure credential storage is not configured.",
        ) from None
    await _upsert(db, _KEY_FLASHPOST_API_KEY, encrypted, admin.id)
    await db.commit()
    return await get_devilpost_config(admin, db)


@router.post("/test", response_model=DevilPostTestResult, dependencies=[Depends(require_csrf)])
async def test_devilpost_connection(admin: SuperAdminUser, db: DbSession) -> DevilPostTestResult:
    api_url_row = await _get_setting(db, _KEY_API_URL)
    api_key_row = await _get_setting(db, _KEY_API_KEY)
    if not api_url_row or not api_url_row.value:
        return DevilPostTestResult(ok=False, detail="API URL não configurada.")
    if not api_key_row or not api_key_row.value:
        return DevilPostTestResult(ok=False, detail="API Key não configurada.")
    try:
        api_key = decrypt_value(str(api_key_row.value))
    except (RuntimeError, ValueError):
        return DevilPostTestResult(ok=False, detail="Não foi possível descriptografar a API Key.")
    base_url = str(api_url_row.value).rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
            response = await client.get(
                f"{base_url}/api/flashpost/health",
                headers={"Authorization": f"Bearer {api_key}"},
            )
        if response.status_code == 200:
            return DevilPostTestResult(ok=True, detail="Conexão estabelecida com sucesso.")
        body = response.text[:300].strip() if response.text else ""
        detail = f"DevilPost retornou HTTP {response.status_code}."
        if body:
            detail += f"\n{body}"
        return DevilPostTestResult(ok=False, detail=detail)
    except httpx.TimeoutException:
        return DevilPostTestResult(ok=False, detail="Timeout ao conectar com a DevilPost.")
    except httpx.HTTPError as exc:
        return DevilPostTestResult(ok=False, detail=f"Erro de rede: {type(exc).__name__}.")


async def get_devilpost_credentials(db: DbSession) -> tuple[str, str, str] | None:
    """Return (api_url, api_key, webhook_secret) if fully configured and enabled, else None."""
    enabled_row = await _get_setting(db, _KEY_ENABLED)
    if not enabled_row or not enabled_row.value:
        return None
    api_url_row = await _get_setting(db, _KEY_API_URL)
    api_key_row = await _get_setting(db, _KEY_API_KEY)
    webhook_row = await _get_setting(db, _KEY_WEBHOOK_SECRET)
    if not api_url_row or not api_key_row or not webhook_row:
        return None
    try:
        api_key = decrypt_value(str(api_key_row.value))
        webhook_secret = decrypt_value(str(webhook_row.value))
    except (RuntimeError, ValueError):
        logger.error("Could not decrypt DevilPost credentials.")
        return None
    return str(api_url_row.value).rstrip("/"), api_key, webhook_secret
