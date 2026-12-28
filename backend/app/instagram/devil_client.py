"""DevilPost HTTP client — FlashPost side of the partner integration.

DevilPost holds Meta tokens; FlashPost relays connections and publishes through
their API. This module encapsulates all outbound calls to devilpost.com.br.
"""

import asyncio
import logging
from dataclasses import dataclass
from typing import Literal

import httpx

logger = logging.getLogger(__name__)

_PUBLISH_POLL_INTERVAL = 10.0  # seconds between GET status polls
_PUBLISH_TIMEOUT_SECONDS = 900  # 15 minutes max


@dataclass
class DevilInitiateResult:
    redirect_url: str


@dataclass
class DevilPublishResult:
    media_id: str


class DevilPostError(Exception):
    """Raised when DevilPost returns an error or the job times out."""


def _headers(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}


async def initiate_connect(
    *,
    api_url: str,
    api_key: str,
    workspace_id: str,
    user_id: str,
    state: str,
    notify_url: str,
    redirect_url: str,
) -> DevilInitiateResult:
    """Call DevilPost's initiate endpoint and return the OAuth redirect URL."""
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
        response = await client.post(
            f"{api_url}/api/flashpost/connect/initiate",
            json={
                "workspace_id": workspace_id,
                "user_id": user_id,
                "state": state,
                "notify_url": notify_url,
                "redirect_url": redirect_url,
            },
            headers=_headers(api_key),
        )
    if response.status_code != 200:
        logger.warning("DevilPost initiate returned HTTP %s: %s", response.status_code, response.text[:200])
        raise DevilPostError(f"DevilPost returned HTTP {response.status_code}")
    data = response.json()
    redirect = data.get("redirect_url") or data.get("authorization_url")
    if not redirect:
        raise DevilPostError("DevilPost initiate response missing redirect_url")
    return DevilInitiateResult(redirect_url=redirect)


async def publish(
    *,
    api_url: str,
    api_key: str,
    devil_account_id: str,
    media_url: str,
    media_type: Literal["IMAGE", "REELS", "STORIES"],
    caption: str | None = None,
    cover_url: str | None = None,
    is_video: bool = False,
) -> DevilPublishResult:
    """Submit a publish job to DevilPost and poll until it finishes."""
    payload: dict = {
        "account_id": devil_account_id,
        "media_url": media_url,
        "media_type": media_type,
    }
    if caption is not None:
        payload["caption"] = caption
    if cover_url is not None and media_type == "REELS":
        payload["cover_url"] = cover_url
    if media_type == "STORIES":
        payload["is_video"] = is_video

    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
        response = await client.post(
            f"{api_url}/api/flashpost/publish",
            json=payload,
            headers=_headers(api_key),
        )

    if response.status_code not in (200, 201, 202):
        logger.warning("DevilPost publish returned HTTP %s: %s", response.status_code, response.text[:200])
        raise DevilPostError(f"DevilPost publish returned HTTP {response.status_code}: {response.text[:200]}")

    data = response.json()
    # IMAGE may come back published immediately
    if data.get("status") == "published" and data.get("media_id"):
        return DevilPublishResult(media_id=str(data["media_id"]))

    job_id = data.get("job_id")
    if not job_id:
        raise DevilPostError("DevilPost publish response missing job_id")

    return await _poll_publish_job(api_url=api_url, api_key=api_key, job_id=job_id)


async def _poll_publish_job(*, api_url: str, api_key: str, job_id: str) -> DevilPublishResult:
    deadline = asyncio.get_event_loop().time() + _PUBLISH_TIMEOUT_SECONDS
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
        while True:
            await asyncio.sleep(_PUBLISH_POLL_INTERVAL)
            if asyncio.get_event_loop().time() >= deadline:
                raise DevilPostError(f"DevilPost publish job {job_id} timed out after 15 minutes")
            response = await client.get(
                f"{api_url}/api/flashpost/publish/{job_id}",
                headers=_headers(api_key),
            )
            if response.status_code != 200:
                logger.warning("DevilPost poll returned HTTP %s", response.status_code)
                continue
            data = response.json()
            job_status = data.get("status")
            if job_status == "published":
                media_id = data.get("media_id")
                if not media_id:
                    raise DevilPostError("DevilPost publish job succeeded but returned no media_id")
                return DevilPublishResult(media_id=str(media_id))
            if job_status == "failed":
                detail = data.get("error") or "unknown error"
                raise DevilPostError(f"DevilPost publish job failed: {detail}")


async def disconnect_account(*, api_url: str, api_key: str, devil_account_id: str) -> None:
    """Notify DevilPost that this account was disconnected on FlashPost's side."""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
            response = await client.delete(
                f"{api_url}/api/flashpost/accounts/{devil_account_id}",
                headers=_headers(api_key),
            )
        if response.status_code not in (200, 204, 404):
            logger.warning(
                "DevilPost disconnect for account %s returned HTTP %s",
                devil_account_id,
                response.status_code,
            )
    except httpx.HTTPError as exc:
        # Non-fatal: the account is already removed locally.
        logger.warning("DevilPost disconnect request failed (%s).", type(exc).__name__)
