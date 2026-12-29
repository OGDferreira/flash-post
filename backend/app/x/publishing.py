"""X (Twitter) publishing via the v2 API.

Docs:
  POST tweet:  https://docs.x.com/x-api/posts/creation/quickstart
  Media upload: https://docs.x.com/x-api/media/upload-media/api-reference/post-media-upload (v1.1 chunked)

Rate limits (Free tier):
  POST /2/tweets: 17/24h per user; 50 reads/24h app-level.
  Paid tiers raise these significantly.
"""
import asyncio
import json
import logging
import mimetypes
from datetime import datetime, timezone
from typing import Any

import httpx

logger = logging.getLogger(__name__)

X_TWEETS_ENDPOINT = "https://api.x.com/2/tweets"
X_MEDIA_UPLOAD_ENDPOINT = "https://upload.twitter.com/1.1/media/upload.json"

RETRY_DELAYS = (5, 15, 60)


class XPublishingError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None, is_definitive: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.is_definitive = is_definitive


def _is_definitive_error(response: httpx.Response) -> bool:
    """True when X clearly rejected the request (not a transient failure)."""
    if response.status_code in (401, 403):
        return True
    if 400 <= response.status_code < 500 and response.status_code != 429:
        return True
    return False


async def _post_with_retry(
    client: httpx.AsyncClient,
    url: str,
    *,
    access_token: str,
    json_body: dict,
) -> dict:
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    last_error: Exception | None = None
    for delay in (*RETRY_DELAYS, None):
        try:
            response = await client.post(url, headers=headers, json=json_body, timeout=30)
        except httpx.TransportError as exc:
            last_error = exc
            if delay is not None:
                await asyncio.sleep(delay)
            continue

        if response.status_code == 201:
            return response.json()

        if _is_definitive_error(response):
            try:
                detail = response.json()
            except Exception:
                detail = response.text
            raise XPublishingError(
                f"X API rejected tweet ({response.status_code}): {detail}",
                status_code=response.status_code,
                is_definitive=True,
            )
        # Transient (429, 5xx) — retry
        last_error = XPublishingError(
            f"X API transient error ({response.status_code}): {response.text}",
            status_code=response.status_code,
        )
        if delay is not None:
            await asyncio.sleep(delay)

    raise last_error or XPublishingError("All retries exhausted posting tweet.")


async def post_tweet(access_token: str, text: str, *, media_ids: list[str] | None = None) -> str:
    """Post a single tweet. Returns the tweet ID."""
    body: dict[str, Any] = {"text": text}
    if media_ids:
        body["media"] = {"media_ids": media_ids}

    async with httpx.AsyncClient() as client:
        result = await _post_with_retry(client, X_TWEETS_ENDPOINT, access_token=access_token, json_body=body)

    tweet_id = result.get("data", {}).get("id")
    if not isinstance(tweet_id, str) or not tweet_id:
        raise XPublishingError(f"Unexpected response from X tweets endpoint: {result}")
    return tweet_id


async def post_thread(access_token: str, tweets: list[dict]) -> list[str]:
    """Post a thread of tweets. Each tweet is {'text': str, 'media_ids': [...]|None}.
    Returns list of tweet IDs in order."""
    tweet_ids: list[str] = []
    reply_to: str | None = None

    async with httpx.AsyncClient() as client:
        for tweet in tweets:
            body: dict[str, Any] = {"text": tweet["text"]}
            if tweet.get("media_ids"):
                body["media"] = {"media_ids": tweet["media_ids"]}
            if reply_to:
                body["reply"] = {"in_reply_to_tweet_id": reply_to}

            result = await _post_with_retry(client, X_TWEETS_ENDPOINT, access_token=access_token, json_body=body)
            tweet_id = result.get("data", {}).get("id")
            if not isinstance(tweet_id, str) or not tweet_id:
                raise XPublishingError(f"Unexpected thread response: {result}")
            tweet_ids.append(tweet_id)
            reply_to = tweet_id

    return tweet_ids


async def upload_media_chunked(
    access_token: str,
    media_bytes: bytes,
    filename: str,
    media_category: str = "tweet_image",
) -> str:
    """Upload media using Twitter v1.1 chunked upload. Returns media_id_string.

    media_category: 'tweet_image' | 'tweet_video' | 'tweet_gif'
    """
    mime_type, _ = mimetypes.guess_type(filename)
    if mime_type is None:
        mime_type = "application/octet-stream"

    total_bytes = len(media_bytes)
    headers = {"Authorization": f"Bearer {access_token}"}

    async with httpx.AsyncClient(timeout=120) as client:
        # INIT
        init_response = await client.post(
            X_MEDIA_UPLOAD_ENDPOINT,
            headers=headers,
            data={
                "command": "INIT",
                "media_type": mime_type,
                "total_bytes": str(total_bytes),
                "media_category": media_category,
            },
        )
        if init_response.status_code not in (200, 201, 202):
            raise XPublishingError(
                f"Media upload INIT failed ({init_response.status_code}): {init_response.text}",
                status_code=init_response.status_code,
                is_definitive=_is_definitive_error(init_response),
            )
        media_id = init_response.json()["media_id_string"]

        # APPEND (5 MB chunks)
        chunk_size = 5 * 1024 * 1024
        segment = 0
        offset = 0
        while offset < total_bytes:
            chunk = media_bytes[offset : offset + chunk_size]
            append_response = await client.post(
                X_MEDIA_UPLOAD_ENDPOINT,
                headers=headers,
                data={"command": "APPEND", "media_id": media_id, "segment_index": str(segment)},
                files={"media": chunk},
            )
            if append_response.status_code not in (200, 204):
                raise XPublishingError(
                    f"Media upload APPEND failed ({append_response.status_code}): {append_response.text}",
                    status_code=append_response.status_code,
                    is_definitive=_is_definitive_error(append_response),
                )
            offset += chunk_size
            segment += 1

        # FINALIZE
        finalize_response = await client.post(
            X_MEDIA_UPLOAD_ENDPOINT,
            headers=headers,
            data={"command": "FINALIZE", "media_id": media_id},
        )
        if finalize_response.status_code not in (200, 201):
            raise XPublishingError(
                f"Media upload FINALIZE failed ({finalize_response.status_code}): {finalize_response.text}",
                status_code=finalize_response.status_code,
                is_definitive=_is_definitive_error(finalize_response),
            )

        # For video: poll until processing is done
        finalize_data = finalize_response.json()
        processing_info = finalize_data.get("processing_info")
        if processing_info:
            await _poll_media_processing(client, media_id, headers)

    return media_id


async def _poll_media_processing(
    client: httpx.AsyncClient,
    media_id: str,
    headers: dict,
    max_attempts: int = 60,
) -> None:
    for _ in range(max_attempts):
        await asyncio.sleep(5)
        status_response = await client.get(
            X_MEDIA_UPLOAD_ENDPOINT,
            headers=headers,
            params={"command": "STATUS", "media_id": media_id},
        )
        if status_response.status_code != 200:
            raise XPublishingError(f"Media STATUS check failed: {status_response.text}")
        info = status_response.json().get("processing_info", {})
        state = info.get("state")
        if state == "succeeded":
            return
        if state == "failed":
            raise XPublishingError(f"X media processing failed: {info}")
        # state == "in_progress" — keep polling
    raise XPublishingError("X media processing timed out.")
