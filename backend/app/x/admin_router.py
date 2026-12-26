"""X Developer settings and integration status — Super Admin only."""
import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.auth.dependencies import DbSession, require_csrf
from app.auth.dependencies import require_authenticated_user
from app.core.config import get_settings
from app.core.security import PlatformRole
from app.models import User

router = APIRouter(prefix="/api/x/admin", tags=["X admin"])


def _require_super_admin(user: User = Depends(require_authenticated_user)) -> User:
    if user.platform_role != PlatformRole.SUPER_ADMIN.value:
        raise HTTPException(status_code=403, detail="Super admin required.")
    return user


@router.get("/config-status")
async def x_config_status(
    _user=Depends(_require_super_admin),
) -> dict:
    """Check which X credentials are set (never returns the actual values)."""
    settings = get_settings()
    return {
        "x_client_id_set": bool(settings.x_client_id),
        "x_client_secret_set": bool(settings.x_client_secret),
        "x_callback_url": settings.x_callback_url,
        "x_publishing_enabled": settings.x_publishing_enabled,
        "config_complete": bool(settings.x_client_id and settings.x_client_secret),
    }


@router.post("/test-connection")
async def test_x_connection(
    _user=Depends(_require_super_admin),
    _csrf=Depends(require_csrf),
) -> dict:
    """Validate that credentials are set and the X API is reachable.
    Does NOT authorize a user; only checks the app-level configuration.
    """
    settings = get_settings()
    result: dict = {
        "credentials_set": bool(settings.x_client_id and settings.x_client_secret),
        "callback_url": settings.x_callback_url,
        "api_reachable": False,
        "error": None,
    }
    if not result["credentials_set"]:
        result["error"] = "X_CLIENT_ID and X_CLIENT_SECRET must be set in the VPS environment."
        return result

    # Try reaching X API root (unauthenticated ping to check connectivity)
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get("https://api.x.com/2/openapi.json")
        result["api_reachable"] = resp.status_code < 500
    except httpx.TransportError as exc:
        result["error"] = f"Network error reaching X API: {exc}"

    return result
