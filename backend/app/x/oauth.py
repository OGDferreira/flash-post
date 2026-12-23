"""X (Twitter) OAuth 2.0 Authorization Code Flow with PKCE.

Docs: https://docs.x.com/fundamentals/authentication/oauth-2-0/user-access-token

Scopes used:
  tweet.read   — read tweets and account info
  tweet.write  — post tweets
  users.read   — read user profile (/2/users/me)
  offline.access — receive refresh tokens for long-lived sessions
"""
import base64
import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx

logger = logging.getLogger(__name__)

X_AUTHORIZATION_ENDPOINT = "https://twitter.com/i/oauth2/authorize"
X_TOKEN_ENDPOINT = "https://api.x.com/2/oauth2/token"
X_REVOKE_ENDPOINT = "https://api.x.com/2/oauth2/revoke"
X_USERS_ME_ENDPOINT = "https://api.x.com/2/users/me"

X_SCOPES = ["tweet.read", "tweet.write", "users.read", "offline.access"]

# X tokens expire after 2 hours; store with a small safety margin.
TOKEN_EXPIRY_SECONDS = 7200
TOKEN_SAFETY_MARGIN_SECONDS = 300


class XOAuthError(ValueError):
    pass


def generate_pkce_pair() -> tuple[str, str]:
    """Return (code_verifier, code_challenge) for PKCE S256."""
    code_verifier = secrets.token_urlsafe(96)  # 128-char URL-safe string
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return code_verifier, code_challenge


def build_authorization_url(
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
) -> str:
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": " ".join(X_SCOPES),
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{X_AUTHORIZATION_ENDPOINT}?{urlencode(params)}"


def _basic_auth_header(client_id: str, client_secret: str) -> str:
    credentials = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    return f"Basic {credentials}"


async def exchange_authorization_code(
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
    code_verifier: str,
) -> dict:
    """Exchange authorization code for access + refresh tokens."""
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            X_TOKEN_ENDPOINT,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": _basic_auth_header(client_id, client_secret),
            },
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "code_verifier": code_verifier,
            },
        )
    if response.status_code != 200:
        try:
            detail = response.json().get("error_description", response.text)
        except Exception:
            detail = response.text
        raise XOAuthError(f"Token exchange failed ({response.status_code}): {detail}")
    return response.json()


async def refresh_access_token(
    client_id: str,
    client_secret: str,
    refresh_token: str,
) -> dict:
    """Refresh an expired access token."""
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            X_TOKEN_ENDPOINT,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": _basic_auth_header(client_id, client_secret),
            },
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
        )
    if response.status_code != 200:
        try:
            detail = response.json().get("error_description", response.text)
        except Exception:
            detail = response.text
        raise XOAuthError(f"Token refresh failed ({response.status_code}): {detail}")
    return response.json()


async def revoke_token(
    client_id: str,
    client_secret: str,
    token: str,
    token_type_hint: str = "access_token",
) -> None:
    """Revoke an access or refresh token (best-effort, errors are logged but not re-raised)."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(
                X_REVOKE_ENDPOINT,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Authorization": _basic_auth_header(client_id, client_secret),
                },
                data={"token": token, "token_type_hint": token_type_hint},
            )
    except Exception as exc:
        logger.warning("X token revocation failed (ignored): %s", exc)


async def fetch_x_user_profile(access_token: str) -> dict:
    """Fetch the connected user's profile from X API v2."""
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get(
            X_USERS_ME_ENDPOINT,
            params={"user.fields": "profile_image_url,name,username"},
            headers={"Authorization": f"Bearer {access_token}"},
        )
    if response.status_code == 401:
        raise XOAuthError("Access token is invalid or expired.")
    if response.status_code != 200:
        raise XOAuthError(f"Failed to fetch X user profile ({response.status_code}): {response.text}")
    payload = response.json()
    data = payload.get("data")
    if not isinstance(data, dict):
        raise XOAuthError("Unexpected response from X users/me endpoint.")
    return data


def token_expires_at_from_seconds(expires_in: int | None) -> datetime:
    seconds = expires_in if isinstance(expires_in, int) and expires_in > 0 else TOKEN_EXPIRY_SECONDS
    return datetime.now(timezone.utc) + timedelta(seconds=seconds - TOKEN_SAFETY_MARGIN_SECONDS)


def is_token_expired(expires_at: datetime | None) -> bool:
    if expires_at is None:
        return True
    return datetime.now(timezone.utc) >= expires_at
