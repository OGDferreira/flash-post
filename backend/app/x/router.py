"""X (Twitter) account management and OAuth 2.0 routes."""
import logging
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import and_, case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import DbSession, OwnerAccess, require_csrf
from app.core.config import get_settings
from app.core.crypto import decrypt_value, encrypt_value
from app.models import User, Workspace, XAccount, XProfileFolder
from app.models.x_loop import XLoop, XPublicationJob
from app.x.oauth import (
    XOAuthError,
    build_authorization_url,
    exchange_authorization_code,
    fetch_x_user_profile,
    generate_pkce_pair,
    is_token_expired,
    refresh_access_token,
    revoke_token,
    token_expires_at_from_seconds,
)

router = APIRouter(prefix="/api/x", tags=["X accounts"])
logger = logging.getLogger(__name__)

_OAUTH_SESSION_KEY = "x_oauth"
_OAUTH_STATE_MAX_AGE_SECONDS = 600


# ---------------------------------------------------------------------------
# OAuth flow
# ---------------------------------------------------------------------------


@router.get("/connect")
async def connect_x_account(
    request: Request,
    db: DbSession,
    owner: OwnerAccess,
) -> RedirectResponse:
    """Redirect user to X authorization page."""
    settings = get_settings()
    if not settings.x_client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="X integration not configured. Add X_CLIENT_ID to the server environment.",
        )

    code_verifier, code_challenge = generate_pkce_pair()
    state = secrets.token_urlsafe(32)

    request.session[_OAUTH_SESSION_KEY] = {
        "state": state,
        "code_verifier": code_verifier,
        "workspace_id": str(owner.workspace.id),
        "user_id": str(owner.user.id),
        "ts": int(datetime.now(timezone.utc).timestamp()),
    }

    url = build_authorization_url(
        client_id=settings.x_client_id,
        redirect_uri=settings.x_callback_url,
        state=state,
        code_challenge=code_challenge,
    )
    return RedirectResponse(url=url)


@router.get("/callback")
async def x_oauth_callback(
    request: Request,
    db: DbSession,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
) -> RedirectResponse:
    """Handle OAuth callback from X."""
    settings = get_settings()
    base_url = settings.public_base_url

    if error:
        logger.warning("X OAuth callback error: %s", error)
        return RedirectResponse(url=f"{base_url}/x/accounts?error=oauth_denied")

    pending = request.session.pop(_OAUTH_SESSION_KEY, None)
    if not pending:
        return RedirectResponse(url=f"{base_url}/x/accounts?error=session_expired")

    # Validate state
    if not isinstance(state, str) or not secrets.compare_digest(pending["state"], state):
        return RedirectResponse(url=f"{base_url}/x/accounts?error=invalid_state")

    # Check age
    age = int(datetime.now(timezone.utc).timestamp()) - pending.get("ts", 0)
    if age > _OAUTH_STATE_MAX_AGE_SECONDS:
        return RedirectResponse(url=f"{base_url}/x/accounts?error=session_expired")

    if not code:
        return RedirectResponse(url=f"{base_url}/x/accounts?error=no_code")

    try:
        token_data = await exchange_authorization_code(
            client_id=settings.x_client_id,
            client_secret=settings.x_client_secret.get_secret_value() if settings.x_client_secret else "",
            code=code,
            redirect_uri=settings.x_callback_url,
            code_verifier=pending["code_verifier"],
        )
    except XOAuthError as exc:
        logger.warning("X token exchange failed: %s", exc)
        return RedirectResponse(url=f"{base_url}/x/accounts?error=token_exchange_failed")

    access_token = token_data.get("access_token")
    refresh_token_val = token_data.get("refresh_token")
    expires_in = token_data.get("expires_in")
    if not access_token:
        return RedirectResponse(url=f"{base_url}/x/accounts?error=no_access_token")

    # Fetch user profile
    try:
        profile = await fetch_x_user_profile(access_token)
    except XOAuthError as exc:
        logger.warning("X profile fetch failed: %s", exc)
        return RedirectResponse(url=f"{base_url}/x/accounts?error=profile_fetch_failed")

    x_user_id = str(profile.get("id", ""))
    username = str(profile.get("username", ""))
    display_name = str(profile.get("name", username))
    profile_image_url = profile.get("profile_image_url")

    workspace_id = uuid.UUID(pending["workspace_id"])
    user_id = uuid.UUID(pending["user_id"])
    now = datetime.now(timezone.utc)

    # Encrypt tokens
    encrypted_access = encrypt_value(access_token)
    encrypted_refresh = encrypt_value(refresh_token_val) if refresh_token_val else None
    token_expires = token_expires_at_from_seconds(expires_in)

    # Upsert account
    existing = await db.scalar(
        select(XAccount).where(
            XAccount.workspace_id == workspace_id,
            XAccount.x_user_id == x_user_id,
        )
    )
    if existing:
        existing.username = username
        existing.display_name = display_name
        existing.profile_image_url = profile_image_url
        existing.encrypted_access_token = encrypted_access
        existing.encrypted_refresh_token = encrypted_refresh
        existing.token_expires_at = token_expires
        existing.status = "connected"
        existing.error_message = None
        existing.updated_at = now
        await db.commit()
    else:
        account = XAccount(
            workspace_id=workspace_id,
            connected_by_user_id=user_id,
            x_user_id=x_user_id,
            username=username,
            display_name=display_name,
            profile_image_url=profile_image_url,
            encrypted_access_token=encrypted_access,
            encrypted_refresh_token=encrypted_refresh,
            token_expires_at=token_expires,
            status="connected",
            first_connected_at=now,
        )
        db.add(account)
        await db.commit()

    return RedirectResponse(url=f"{base_url}/x/accounts?connected=1")


# ---------------------------------------------------------------------------
# Account management
# ---------------------------------------------------------------------------


@router.get("/accounts")
async def list_x_accounts(
    db: DbSession,
    owner: OwnerAccess,
) -> dict:
    accounts = (
        await db.scalars(
            select(XAccount)
            .where(XAccount.workspace_id == owner.workspace.id)
            .order_by(XAccount.first_connected_at.desc())
        )
    ).all()
    return {
        "accounts": [_account_response(a) for a in accounts],
        "total": len(accounts),
    }


@router.get("/accounts/{account_id}")
async def get_x_account(
    account_id: uuid.UUID,
    db: DbSession,
    owner: OwnerAccess,
) -> dict:
    account = await _get_owned_account(db, account_id, owner.workspace.id)
    return _account_response(account)


@router.delete("/accounts/{account_id}")
async def disconnect_x_account(
    account_id: uuid.UUID,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    account = await _get_owned_account(db, account_id, owner.workspace.id)
    settings = get_settings()
    # Best-effort token revocation
    if settings.x_client_id and account.encrypted_access_token:
        try:
            access_token = decrypt_value(account.encrypted_access_token)
            await revoke_token(
                settings.x_client_id,
                settings.x_client_secret.get_secret_value() if settings.x_client_secret else "",
                access_token,
                token_type_hint="access_token",
            )
        except Exception:
            pass
    account.status = "disconnected"
    account.encrypted_access_token = None
    account.encrypted_refresh_token = None
    account.token_expires_at = None
    account.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return {"ok": True}


@router.post("/accounts/{account_id}/reconnect")
async def reconnect_x_account(
    account_id: uuid.UUID,
    db: DbSession,
    owner: OwnerAccess,
    request: Request,
    _csrf=Depends(require_csrf),
) -> RedirectResponse:
    """Restart OAuth for an existing account (re-authorizes)."""
    await _get_owned_account(db, account_id, owner.workspace.id)
    # Store account_id in session so callback can update instead of create
    request.session["x_reconnect_account_id"] = str(account_id)
    return await connect_x_account(request, db, owner)


# ---------------------------------------------------------------------------
# Token refresh (internal helper, also called by scheduler)
# ---------------------------------------------------------------------------


async def ensure_fresh_token(db: AsyncSession, account: XAccount) -> str:
    """Return a valid access token, refreshing if needed. Raises if unable."""
    settings = get_settings()
    if not account.encrypted_access_token:
        raise ValueError(f"X account {account.id} has no access token.")

    if not is_token_expired(account.token_expires_at):
        return decrypt_value(account.encrypted_access_token)

    if not account.encrypted_refresh_token:
        account.status = "error"
        account.error_message = "Token expired and no refresh token available."
        await db.commit()
        raise ValueError(f"X account {account.username}: token expired, no refresh token.")

    if not settings.x_client_id or not settings.x_client_secret:
        raise ValueError("X client credentials not configured.")

    try:
        refresh_token = decrypt_value(account.encrypted_refresh_token)
        token_data = await refresh_access_token(
            client_id=settings.x_client_id,
            client_secret=settings.x_client_secret.get_secret_value(),
            refresh_token=refresh_token,
        )
    except XOAuthError as exc:
        account.status = "error"
        account.error_message = f"Token refresh failed: {exc}"
        await db.commit()
        raise ValueError(f"X account {account.username} token refresh failed: {exc}") from exc

    new_access = token_data["access_token"]
    new_refresh = token_data.get("refresh_token", refresh_token)
    expires_in = token_data.get("expires_in")

    account.encrypted_access_token = encrypt_value(new_access)
    account.encrypted_refresh_token = encrypt_value(new_refresh)
    account.token_expires_at = token_expires_at_from_seconds(expires_in)
    account.status = "connected"
    account.error_message = None
    account.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return new_access


# ---------------------------------------------------------------------------
# Dashboard summary
# ---------------------------------------------------------------------------


def _period_bounds(period: str, start_date: str | None, end_date: str | None):
    """Return (start, end) UTC datetimes for a named period, or None for 'all'."""
    from zoneinfo import ZoneInfo
    import datetime as dt

    tz = ZoneInfo("America/Sao_Paulo")
    now = datetime.now(timezone.utc).astimezone(tz)
    today = now.date()

    if period == "today":
        d_start = dt.datetime.combine(today, dt.time.min, tzinfo=tz)
        d_end = dt.datetime.combine(today, dt.time.max, tzinfo=tz)
    elif period == "yesterday":
        yesterday = today - dt.timedelta(days=1)
        d_start = dt.datetime.combine(yesterday, dt.time.min, tzinfo=tz)
        d_end = dt.datetime.combine(yesterday, dt.time.max, tzinfo=tz)
    elif period == "7d":
        d_start = dt.datetime.combine(today - dt.timedelta(days=6), dt.time.min, tzinfo=tz)
        d_end = dt.datetime.combine(today, dt.time.max, tzinfo=tz)
    elif period == "30d":
        d_start = dt.datetime.combine(today - dt.timedelta(days=29), dt.time.min, tzinfo=tz)
        d_end = dt.datetime.combine(today, dt.time.max, tzinfo=tz)
    elif period == "custom" and start_date and end_date:
        d_start = dt.datetime.combine(dt.date.fromisoformat(start_date), dt.time.min, tzinfo=tz)
        d_end = dt.datetime.combine(dt.date.fromisoformat(end_date), dt.time.max, tzinfo=tz)
    else:
        return None, None

    return d_start.astimezone(timezone.utc), d_end.astimezone(timezone.utc)


@router.get("/summary")
async def x_dashboard_summary(
    db: DbSession,
    owner: OwnerAccess,
    period: str = Query(default="today"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
) -> dict:
    """Aggregate metrics for the X dashboard panel."""
    ws_id = owner.workspace.id
    p_start, p_end = _period_bounds(period, start_date, end_date)

    # --- Active accounts ---
    all_accounts = (
        await db.scalars(select(XAccount).where(XAccount.workspace_id == ws_id))
    ).all()
    active_accounts = [a for a in all_accounts if a.status == "connected"]

    # --- Period connections ---
    connected_period = 0
    disconnected_period = 0
    if p_start and p_end:
        connected_period = sum(
            1 for a in all_accounts
            if a.first_connected_at and p_start <= a.first_connected_at <= p_end
        )
        disconnected_period = sum(
            1 for a in all_accounts
            if a.status != "connected"
            and a.updated_at and p_start <= a.updated_at <= p_end
        )

    # --- Publications in period ---
    pub_q = select(func.count()).where(
        XPublicationJob.workspace_id == ws_id,
        XPublicationJob.status == "confirmed",
    )
    if p_start and p_end:
        pub_q = pub_q.where(
            XPublicationJob.published_at >= p_start,
            XPublicationJob.published_at <= p_end,
        )
    published_period: int = await db.scalar(pub_q) or 0

    # --- Active loops ---
    active_loops: int = await db.scalar(
        select(func.count()).where(
            XLoop.workspace_id == ws_id,
            XLoop.status == "active",
        )
    ) or 0

    # --- Top accounts by all-time publication count ---
    top_accounts = sorted(all_accounts, key=lambda a: a.publication_count, reverse=True)[:10]

    # --- Daily publication counts for rendimento chart (last 30 days) ---
    import datetime as dt
    from zoneinfo import ZoneInfo
    chart_end = datetime.now(timezone.utc)
    chart_start = chart_end - dt.timedelta(days=29)
    rows = (
        await db.execute(
            select(
                func.date_trunc("day", XPublicationJob.published_at).label("day"),
                func.count().label("count"),
            )
            .where(
                XPublicationJob.workspace_id == ws_id,
                XPublicationJob.status == "confirmed",
                XPublicationJob.published_at >= chart_start,
            )
            .group_by("day")
            .order_by("day")
        )
    ).all()
    daily_chart = [{"date": r.day.date().isoformat(), "value": r.count} for r in rows]

    return {
        "active_accounts": len(active_accounts),
        "total_accounts": len(all_accounts),
        "active_loops": active_loops,
        "connected_period": connected_period,
        "disconnected_period": disconnected_period,
        "published_period": published_period,
        "top_accounts": [
            {
                "username": a.username,
                "display_name": a.display_name,
                "profile_image_url": a.profile_image_url,
                "publication_count": a.publication_count,
                "status": a.status,
            }
            for a in top_accounts
        ],
        "daily_chart": daily_chart,
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _get_owned_account(db: AsyncSession, account_id: uuid.UUID, workspace_id: uuid.UUID) -> XAccount:
    account = await db.get(XAccount, account_id)
    if account is None or account.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="X account not found.")
    return account


def _account_response(account: XAccount) -> dict:
    return {
        "id": str(account.id),
        "x_user_id": account.x_user_id,
        "username": account.username,
        "display_name": account.display_name,
        "profile_image_url": account.profile_image_url,
        "status": account.status,
        "error_message": account.error_message,
        "publication_count": account.publication_count,
        "last_published_at": account.last_published_at.isoformat() if account.last_published_at else None,
        "first_connected_at": account.first_connected_at.isoformat() if account.first_connected_at else None,
        "folder_id": str(account.folder_id) if account.folder_id else None,
        "token_expires_at": account.token_expires_at.isoformat() if account.token_expires_at else None,
    }
