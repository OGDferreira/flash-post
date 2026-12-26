# Instagram connection links: shareable URLs that connect an IG account to a workspace
# without requiring the user to be logged in to FlashPost.
import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select

from app.auth.dependencies import DbSession, OwnerAccess
from app.core.config import get_settings
from app.core.crypto import decrypt_value
from app.instagram.oauth import (
    UNIFIED_CREDENTIAL_KIND,
    build_authorization_url,
    build_unified_authorization_url,
)
from app.models import (
    InstagramAppCredential,
    InstagramConnectionLink,
    User,
    Workspace,
    WorkspaceMember,
)
from app.core.security import WorkspaceRole

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/instagram", tags=["Instagram connection links"])


# ------------------------------------------------------------------
# State helpers — reuse same mechanism as instagram/router.py
# ------------------------------------------------------------------

_OAUTH_STATE_MAX_AGE_SECONDS = 600


def _sign_state(pending: dict) -> str:
    body = base64.urlsafe_b64encode(json.dumps(pending, separators=(",", ":")).encode()).decode().rstrip("=")
    signature = hmac.new(get_settings().session_signing_key.encode(), body.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{body}.{signature}"


def _redirect_uri() -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/api/instagram/callback"


# ------------------------------------------------------------------
# Schemas
# ------------------------------------------------------------------

class ConnectionLinkCreate(BaseModel):
    app_id: uuid.UUID | None = None
    use_platform: bool = False
    label: str | None = None


class ConnectionLinkResponse(BaseModel):
    id: str
    token: str
    url: str
    label: str | None
    app_name: str | None
    use_platform: bool
    created_at: str
    used_count: int


# ------------------------------------------------------------------
# Owner-only CRUD
# ------------------------------------------------------------------

@router.post("/connection-links", response_model=ConnectionLinkResponse)
async def create_connection_link(
    payload: ConnectionLinkCreate,
    access: OwnerAccess,
    db: DbSession,
) -> ConnectionLinkResponse:
    settings = get_settings()
    if settings.master_encryption_key is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Secure credential storage must be enabled to generate connection links.",
        )

    app_name: str | None = None

    if payload.use_platform:
        ig_app_id = (settings.ig_app_id or "").strip()
        ig_app_secret = settings.ig_app_secret.get_secret_value().strip() if settings.ig_app_secret else ""
        if not ig_app_id or not ig_app_secret:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="O app da plataforma não está configurado.",
            )
    elif payload.app_id is not None:
        credential = await db.scalar(
            select(InstagramAppCredential).where(
                InstagramAppCredential.id == payload.app_id,
                InstagramAppCredential.workspace_id == access.workspace.id,
            )
        )
        if credential is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="App não encontrado.")
        app_name = credential.display_name
    else:
        # Use the workspace's selected app
        credential = await db.scalar(
            select(InstagramAppCredential).where(
                InstagramAppCredential.workspace_id == access.workspace.id,
                InstagramAppCredential.is_selected.is_(True),
            )
        )
        if credential is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Selecione um app Meta ou marque use_platform=true.",
            )
        payload = ConnectionLinkCreate(
            app_id=credential.id,
            use_platform=False,
            label=payload.label,
        )
        app_name = credential.display_name

    link = InstagramConnectionLink(
        workspace_id=access.workspace.id,
        created_by_user_id=access.membership.user_id,
        app_id=payload.app_id if not payload.use_platform else None,
        use_platform=payload.use_platform,
        label=payload.label,
    )
    db.add(link)
    await db.commit()
    await db.refresh(link)

    base_url = settings.public_base_url.rstrip("/")
    return ConnectionLinkResponse(
        id=str(link.id),
        token=link.token,
        url=f"{base_url}/connect/{link.token}",
        label=link.label,
        app_name="App da plataforma (FlashPost)" if link.use_platform else app_name,
        use_platform=link.use_platform,
        created_at=link.created_at.isoformat(),
        used_count=link.used_count,
    )


@router.get("/connection-links", response_model=list[ConnectionLinkResponse])
async def list_connection_links(
    access: OwnerAccess,
    db: DbSession,
) -> list[ConnectionLinkResponse]:
    rows = (
        await db.execute(
            select(InstagramConnectionLink, InstagramAppCredential)
            .outerjoin(
                InstagramAppCredential,
                InstagramConnectionLink.app_id == InstagramAppCredential.id,
            )
            .where(InstagramConnectionLink.workspace_id == access.workspace.id)
            .order_by(InstagramConnectionLink.created_at.desc())
        )
    ).all()
    base_url = get_settings().public_base_url.rstrip("/")
    return [
        ConnectionLinkResponse(
            id=str(link.id),
            token=link.token,
            url=f"{base_url}/connect/{link.token}",
            label=link.label,
            app_name="App da plataforma (FlashPost)" if link.use_platform else (cred.display_name if cred else None),
            use_platform=link.use_platform,
            created_at=link.created_at.isoformat(),
            used_count=link.used_count,
        )
        for link, cred in rows
    ]


@router.delete("/connection-links/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_connection_link(
    link_id: uuid.UUID,
    access: OwnerAccess,
    db: DbSession,
) -> None:
    link = await db.scalar(
        select(InstagramConnectionLink).where(
            InstagramConnectionLink.id == link_id,
            InstagramConnectionLink.workspace_id == access.workspace.id,
        )
    )
    if link is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link não encontrado.")
    await db.delete(link)
    await db.commit()


# ------------------------------------------------------------------
# Public endpoint — no authentication required
# ------------------------------------------------------------------

@router.get("/public/connect/{token}", include_in_schema=False)
async def public_connect_redirect(token: str, db: DbSession) -> RedirectResponse:
    """Resolve a connection link token and redirect to the Instagram OAuth screen."""
    settings = get_settings()
    base_url = settings.public_base_url.rstrip("/")

    link = await db.scalar(
        select(InstagramConnectionLink).where(InstagramConnectionLink.token == token)
    )
    if link is None:
        return RedirectResponse(f"{base_url}/connect/invalid", status_code=302)

    # Check expiry
    if link.expires_at is not None:
        now = datetime.now(timezone.utc)
        exp = link.expires_at if link.expires_at.tzinfo else link.expires_at.replace(tzinfo=timezone.utc)
        if now > exp:
            return RedirectResponse(f"{base_url}/connect/invalid", status_code=302)

    # Resolve the workspace owner — we need a valid user to associate the new account
    workspace = await db.scalar(
        select(Workspace).where(
            Workspace.id == link.workspace_id,
            Workspace.status == "ACTIVE",
        )
    )
    if workspace is None:
        return RedirectResponse(f"{base_url}/connect/invalid", status_code=302)

    # Prefer the link creator; fall back to any OWNER of the workspace
    user_id = link.created_by_user_id
    if user_id is not None:
        user = await db.scalar(select(User).where(User.id == user_id, User.is_active.is_(True)))
        if user is None:
            user_id = None

    if user_id is None:
        # Fallback: any active owner of the workspace
        membership = await db.scalar(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == link.workspace_id,
                WorkspaceMember.role == WorkspaceRole.OWNER.value,
                WorkspaceMember.status == "ACTIVE",
            )
        )
        if membership is None:
            return RedirectResponse(f"{base_url}/connect/invalid", status_code=302)
        user_id = membership.user_id

    if settings.master_encryption_key is None:
        return RedirectResponse(f"{base_url}/connect/invalid", status_code=302)

    if link.use_platform:
        ig_app_id = (settings.ig_app_id or "").strip()
        ig_app_secret = settings.ig_app_secret.get_secret_value().strip() if settings.ig_app_secret else ""
        if not ig_app_id or not ig_app_secret:
            return RedirectResponse(f"{base_url}/connect/invalid", status_code=302)
        state = _sign_state({
            "nonce": secrets.token_urlsafe(8),
            "user_id": str(user_id),
            "workspace_id": str(link.workspace_id),
            "platform": True,
            "connection_link": True,
            "connection_link_token": link.token,
            "created_at": int(time.time()),
            "return_to": "/connect/success",
        })
        authorization_url = build_authorization_url(ig_app_id, _redirect_uri(), state)
    elif link.app_id is not None:
        credential = await db.scalar(
            select(InstagramAppCredential).where(InstagramAppCredential.id == link.app_id)
        )
        if credential is None:
            return RedirectResponse(f"{base_url}/connect/invalid", status_code=302)
        try:
            app_secret = decrypt_value(credential.encrypted_app_secret)
        except (RuntimeError, ValueError):
            return RedirectResponse(f"{base_url}/connect/invalid", status_code=302)
        state = _sign_state({
            "nonce": secrets.token_urlsafe(8),
            "user_id": str(user_id),
            "workspace_id": str(link.workspace_id),
            "meta_app_id": str(credential.id),
            "credential_revision": str(credential.revision),
            "connection_link": True,
            "connection_link_token": link.token,
            "created_at": int(time.time()),
            "return_to": "/connect/success",
        })
        if credential.credential_kind == UNIFIED_CREDENTIAL_KIND:
            if not credential.config_id:
                return RedirectResponse(f"{base_url}/connect/invalid", status_code=302)
            authorization_url = build_unified_authorization_url(
                credential.app_id, _redirect_uri(), state, credential.config_id
            )
        else:
            authorization_url = build_authorization_url(credential.app_id, _redirect_uri(), state)
    else:
        return RedirectResponse(f"{base_url}/connect/invalid", status_code=302)

    return RedirectResponse(authorization_url, status_code=302)
