"""X loop scheduler — fires pending publication jobs for active X loops.

Each tick:
1. Finds X loops with status='active' and next_run_at <= now.
2. For each loop, finds accounts whose per-account next_publish_at is due.
3. Claims a job (INSERT with partial unique index preventing duplicates).
4. Publishes via the X API (using per-account token, refreshing if needed).
5. Records the result and advances the playlist cursor.

Idempotency: the partial unique index on x_publication_jobs ensures only one
active job per (loop, account) exists at a time.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session_factory
from app.models import (
    XAccount,
    XLoop,
    XLoopAccount,
    XLoopAccountState,
    XLoopMedia,
    XMedia,
    XPublicationJob,
    XApiUsage,
)
from app.models.x_loop import ACTIVE_JOB_STATUSES, JOB_CONFIRMED, JOB_FAILED, JOB_PUBLISHING

logger = logging.getLogger(__name__)

# X free tier: 17 tweets per 24h per user. We use this as the default limit.
X_DEFAULT_DAILY_LIMIT = 17
# Advisory lock key to prevent concurrent schedulers from double-firing
_X_SCHEDULER_LOCK = 731904290


async def run_x_loop_scheduler_tick() -> None:
    """One scheduler tick: claim and publish due X loop jobs."""
    from app.core.database import get_engine
    engine = get_engine()
    async with engine.connect() as conn:
        try:
            acquired = await conn.scalar(
                __import__("sqlalchemy", fromlist=["text"]).text(
                    "SELECT pg_try_advisory_lock(:key)"
                ),
                {"key": _X_SCHEDULER_LOCK},
            )
        except Exception:
            acquired = True  # Non-postgres: proceed without lock
        if not acquired:
            return
        try:
            await _run_tick()
        finally:
            try:
                await conn.execute(
                    __import__("sqlalchemy", fromlist=["text"]).text(
                        "SELECT pg_advisory_unlock(:key)"
                    ),
                    {"key": _X_SCHEDULER_LOCK},
                )
            except Exception:
                pass


async def _run_tick() -> None:
    now = datetime.now(timezone.utc)
    async with get_session_factory()() as db:
        due_loops = (
            await db.scalars(
                select(XLoop).where(
                    XLoop.status == "active",
                    XLoop.next_run_at <= now,
                )
            )
        ).all()

    for loop in due_loops:
        try:
            await _process_loop(loop.id, now)
        except Exception as exc:
            logger.error("X scheduler error processing loop %s: %s", loop.id, exc)


async def _process_loop(loop_id, now: datetime) -> None:
    async with get_session_factory()() as db:
        loop = await db.get(XLoop, loop_id)
        if loop is None or loop.status != "active":
            return

        media_pool = await _get_media_pool(db, loop)
        if not media_pool:
            # No media: bump next_run_at and bail
            loop.next_run_at = now + timedelta(minutes=loop.interval_min_minutes)
            await db.commit()
            return

        # Get accounts due for publishing
        due_accounts = await _get_due_accounts(db, loop, now)
        loop.last_run_at = now
        loop.next_run_at = now + _random_interval(loop)
        await db.commit()

    # Publish each due account concurrently (up to 8 at a time)
    sem = asyncio.Semaphore(8)

    async def publish_one(account_id, state_id, media) -> None:
        async with sem:
            await _publish_account(loop_id, account_id, state_id, media)

    tasks = [
        asyncio.create_task(publish_one(acc_id, state_id, media))
        for acc_id, state_id, media in due_accounts
    ]
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


async def _get_media_pool(db: AsyncSession, loop: XLoop) -> list[XMedia]:
    return (
        await db.scalars(
            select(XMedia)
            .join(XLoopMedia, XLoopMedia.media_id == XMedia.id)
            .where(XLoopMedia.loop_id == loop.id)
            .order_by(XLoopMedia.position, XLoopMedia.id)
        )
    ).all()


async def _get_due_accounts(
    db: AsyncSession, loop: XLoop, now: datetime
) -> list[tuple]:
    """Return list of (account_id, state_id, media) for accounts ready to publish."""
    # All accounts in this loop
    account_ids = (
        await db.scalars(
            select(XLoopAccount.account_id).where(XLoopAccount.loop_id == loop.id)
        )
    ).all()
    if not account_ids:
        return []

    media_pool = await _get_media_pool(db, loop)
    if not media_pool:
        return []

    result = []
    for account_id in account_ids:
        # Get or create state
        state = await db.scalar(
            select(XLoopAccountState).where(
                XLoopAccountState.loop_id == loop.id,
                XLoopAccountState.account_id == account_id,
            )
        )
        if state is None:
            state = XLoopAccountState(loop_id=loop.id, account_id=account_id, playlist_position=0)
            db.add(state)
            await db.flush()

        if state.next_publish_at and state.next_publish_at > now:
            continue  # Not due yet

        # Check daily limit
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today_count = await db.scalar(
            select(func.count()).where(
                XPublicationJob.loop_id == loop.id,
                XPublicationJob.account_id == account_id,
                XPublicationJob.status.in_((*ACTIVE_JOB_STATUSES, JOB_CONFIRMED)),
                XPublicationJob.created_at >= today_start,
            )
        )
        if (today_count or 0) >= loop.daily_limit_per_account:
            continue

        # Check no active job already (belt-and-suspenders; partial unique index is authoritative)
        active = await db.scalar(
            select(XPublicationJob.id).where(
                XPublicationJob.loop_id == loop.id,
                XPublicationJob.account_id == account_id,
                XPublicationJob.status.in_(ACTIVE_JOB_STATUSES),
            )
        )
        if active:
            continue

        # Pick current media
        pos = state.playlist_position % len(media_pool)
        media = media_pool[pos]
        result.append((account_id, state.id, media))

    await db.commit()
    return result


async def _publish_account(loop_id, account_id, state_id, media: XMedia) -> None:
    from app.x.router import ensure_fresh_token
    from app.x.publishing import post_tweet, post_thread, XPublishingError

    async with get_session_factory()() as db:
        account = await db.get(XAccount, account_id)
        state = await db.get(XLoopAccountState, state_id)
        loop = await db.get(XLoop, loop_id)
        if not account or not state or not loop:
            return
        if account.status == "disconnected":
            return

        # Claim a job
        job = XPublicationJob(
            loop_id=loop_id,
            account_id=account_id,
            media_id=media.id,
            status=JOB_PUBLISHING,
        )
        db.add(job)
        try:
            await db.flush()
            await db.commit()
        except IntegrityError:
            await db.rollback()
            logger.debug("X job duplicate for loop=%s account=%s, skipping.", loop_id, account_id)
            return

    # Publish outside the main session
    tweet_id: str | None = None
    error: str | None = None
    success = False

    try:
        async with get_session_factory()() as db:
            account = await db.get(XAccount, account_id)
            access_token = await ensure_fresh_token(db, account)

        # Determine what to publish
        if media.thread_config:
            try:
                tweets = json.loads(media.thread_config)
            except Exception:
                tweets = [{"text": media.tweet_text or ""}]
            tweet_ids = await post_thread(access_token, tweets)
            tweet_id = tweet_ids[0] if tweet_ids else None
        else:
            tweet_id = await post_tweet(access_token, text=media.tweet_text or "")

        success = True
    except XPublishingError as exc:
        error = str(exc)
        logger.warning("X publish failed for account %s: %s", account_id, exc)
    except Exception as exc:
        error = str(exc)
        logger.error("X publish unexpected error for account %s: %s", account_id, exc)

    # Record result
    async with get_session_factory()() as db:
        job_row = await db.get(XPublicationJob, job.id)
        state_row = await db.get(XLoopAccountState, state_id)
        account_row = await db.get(XAccount, account_id)
        loop_row = await db.get(XLoop, loop_id)
        if not job_row or not state_row:
            return

        now = datetime.now(timezone.utc)
        if success:
            job_row.status = JOB_CONFIRMED
            job_row.tweet_id = tweet_id
            job_row.published_at = now
            if state_row:
                media_pool = await _get_media_pool(db, loop_row)
                state_row.playlist_position = (state_row.playlist_position + 1) % max(len(media_pool), 1)
                state_row.next_publish_at = now + _random_interval(loop_row)
            if account_row:
                account_row.publication_count = (account_row.publication_count or 0) + 1
                account_row.last_published_at = now
                account_row.status = "connected"
                account_row.error_message = None
        else:
            job_row.status = JOB_FAILED
            job_row.error_message = error
            if account_row and "token" in (error or "").lower():
                account_row.status = "error"
                account_row.error_message = error

        await db.commit()


def _random_interval(loop: XLoop) -> timedelta:
    low = max(int(loop.interval_min_minutes), 1)
    high = max(int(loop.interval_max_minutes), low)
    return timedelta(minutes=low if low == high else random.randint(low, high))
