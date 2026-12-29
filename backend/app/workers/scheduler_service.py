import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import get_engine, get_session_factory
from app.instagram.insights_sync import sync_workspace_accounts
from app.models import InstagramAccount
from app.notifications.goals import run_daily_views_goal_tick
from app.notifications.milestones import run_milestones_tick
from app.workers.loop_scheduler import run_loop_scheduler_tick

logger = logging.getLogger(__name__)
_POSTGRES_ADVISORY_LOCK_KEY = 731904281
_GOALS_ADVISORY_LOCK_KEY = 731904282
_INSIGHTS_ADVISORY_LOCK_KEY = 731904283
_BOTS_ADVISORY_LOCK_KEY = 731904284
_SHARED_LOOPS_ADVISORY_LOCK_KEY = 731904285
_CHAT_CLEANUP_ADVISORY_LOCK_KEY = 731904286
_SUBSCRIPTIONS_ADVISORY_LOCK_KEY = 731904287
_SCHEDULED_POSTS_ADVISORY_LOCK_KEY = 731904288
_X_LOOPS_ADVISORY_LOCK_KEY = 731904290
CHAT_CLEANUP_MINUTES = 30
SUBSCRIPTIONS_SWEEP_MINUTES = 60
# One-off scheduled posts/stories are checked often so they fire near their time.
_SCHEDULED_POSTS_INTERVAL_SECONDS = 60
SHARED_LOOPS_SYNC_MINUTES = 10
_BOT_JOBS_INTERVAL_SECONDS = 5
_BOT_RECONCILE_EVERY_TICKS = 2  # about every 10 seconds
_bot_ticks = 0
INSIGHTS_SYNC_HOURS = 3


async def _sync_insights_once() -> None:
    from datetime import datetime, timezone

    from sqlalchemy import select

    async with get_session_factory()() as db:
        account_ids = (
            await db.scalars(
                select(InstagramAccount.id).where(
                    InstagramAccount.status == "connected",
                    InstagramAccount.encrypted_access_token.is_not(None),
                    InstagramAccount.token_expires_at > datetime.now(timezone.utc),
                )
            )
        ).all()
    for account_id in account_ids:
        # One session per account so a failure never blocks the others.
        async with get_session_factory()() as db:
            try:
                await sync_workspace_accounts(db, [account_id])
            except Exception as exc:
                await db.rollback()
                logger.warning("Insights sync skipped account %s (%s).", account_id, type(exc).__name__)


async def _run_insights_sync_with_database_lock() -> None:
    engine = get_engine()
    try:
        if engine.dialect.name != "postgresql":
            await _sync_insights_once()
            return
        async with engine.connect() as connection:
            acquired = await connection.scalar(
                text("SELECT pg_try_advisory_lock(:lock_key)"),
                {"lock_key": _INSIGHTS_ADVISORY_LOCK_KEY},
            )
            if not acquired:
                return
            try:
                await _sync_insights_once()
            finally:
                await connection.execute(
                    text("SELECT pg_advisory_unlock(:lock_key)"),
                    {"lock_key": _INSIGHTS_ADVISORY_LOCK_KEY},
                )
    except Exception as exc:
        logger.error("Insights sync failed (%s); it will retry.", type(exc).__name__)
_LOOP_TICK_INTERVAL_SECONDS = 60


async def _run_goals_once() -> None:
    # One Meta Insights read per account serves both goals and milestones.
    views_cache: dict = {}
    async with get_session_factory()() as db:
        delivered = await run_daily_views_goal_tick(db, views_cache=views_cache)
    if delivered:
        logger.info("Daily views goals: %s push notification(s) delivered.", delivered)
    async with get_session_factory()() as db:
        milestones = await run_milestones_tick(db, views_cache=views_cache)
    if milestones:
        logger.info("Milestones: %s push notification(s) delivered.", milestones)


async def _run_goals_tick_with_database_lock() -> None:
    """Separate lock from the loop worker so goal checks never delay publishing."""
    engine = get_engine()
    try:
        if engine.dialect.name != "postgresql":
            await _run_goals_once()
            return
        async with engine.connect() as connection:
            acquired = await connection.scalar(
                text("SELECT pg_try_advisory_lock(:lock_key)"),
                {"lock_key": _GOALS_ADVISORY_LOCK_KEY},
            )
            if not acquired:
                return
            try:
                await _run_goals_once()
            finally:
                await connection.execute(
                    text("SELECT pg_advisory_unlock(:lock_key)"),
                    {"lock_key": _GOALS_ADVISORY_LOCK_KEY},
                )
    except Exception as exc:
        logger.error("Daily views goal tick failed (%s); it will retry.", type(exc).__name__)


async def _run_bots_once() -> None:
    global _bot_ticks
    from app.bots.campaigns import run_campaigns
    from app.bots.engine import reconcile_pending_orders, refresh_send_rate, run_due_jobs
    from app.bots.scheduling import apply_bot_schedules

    async with get_session_factory()() as db:
        await apply_bot_schedules(db)
    async with get_session_factory()() as db:
        await refresh_send_rate(db)  # keep the per-bot send rate in sync with the panel setting
        await run_due_jobs(db)
    async with get_session_factory()() as db:
        await run_campaigns(db)
    _bot_ticks += 1
    if _bot_ticks % _BOT_RECONCILE_EVERY_TICKS == 0:
        async with get_session_factory()() as db:
            await reconcile_pending_orders(db)


async def _run_bots_tick_with_database_lock() -> None:
    """Delayed bot messages, PIX expiry, subscription ends and PIX reconciliation."""
    engine = get_engine()
    try:
        if engine.dialect.name != "postgresql":
            await _run_bots_once()
            return
        async with engine.connect() as connection:
            acquired = await connection.scalar(
                text("SELECT pg_try_advisory_lock(:lock_key)"),
                {"lock_key": _BOTS_ADVISORY_LOCK_KEY},
            )
            if not acquired:
                return
            try:
                await _run_bots_once()
            finally:
                await connection.execute(
                    text("SELECT pg_advisory_unlock(:lock_key)"),
                    {"lock_key": _BOTS_ADVISORY_LOCK_KEY},
                )
    except Exception as exc:
        logger.error("Bot tick failed (%s); it will retry.", type(exc).__name__)


async def _sync_shared_loops_once() -> None:
    from app.partners.service import sync_all_shared_loops

    async with get_session_factory()() as db:
        await sync_all_shared_loops(db)


async def _run_shared_loops_sync_with_database_lock() -> None:
    """Partners' linked loops follow the chief's loop (new media, schedule, unsharing)."""
    engine = get_engine()
    try:
        if engine.dialect.name != "postgresql":
            await _sync_shared_loops_once()
            return
        async with engine.connect() as connection:
            acquired = await connection.scalar(
                text("SELECT pg_try_advisory_lock(:lock_key)"),
                {"lock_key": _SHARED_LOOPS_ADVISORY_LOCK_KEY},
            )
            if not acquired:
                return
            try:
                await _sync_shared_loops_once()
            finally:
                await connection.execute(
                    text("SELECT pg_advisory_unlock(:lock_key)"),
                    {"lock_key": _SHARED_LOOPS_ADVISORY_LOCK_KEY},
                )
    except Exception as exc:
        logger.error("Shared loops sync failed (%s); it will retry.", type(exc).__name__)


async def _run_tick_with_database_lock() -> None:
    engine = get_engine()
    if engine.dialect.name != "postgresql":
        try:
            await run_loop_scheduler_tick()
        except Exception as exc:
            logger.error(
                "Loop scheduler tick failed before completion (%s); "
                "the next scheduled tick will retry.",
                type(exc).__name__,
            )
        return

    try:
        async with engine.connect() as connection:
            acquired = await connection.scalar(
                text("SELECT pg_try_advisory_lock(:lock_key)"),
                {"lock_key": _POSTGRES_ADVISORY_LOCK_KEY},
            )
            if not acquired:
                logger.debug("Another Flash instance owns the scheduler lock.")
                return
            try:
                await run_loop_scheduler_tick()
            except Exception as exc:
                logger.error(
                    "Loop scheduler tick failed before completion (%s); "
                    "the next scheduled tick will retry.",
                    type(exc).__name__,
                )
            finally:
                await connection.execute(
                    text("SELECT pg_advisory_unlock(:lock_key)"),
                    {"lock_key": _POSTGRES_ADVISORY_LOCK_KEY},
                )
    except Exception as exc:
        logger.error(
            "Loop scheduler could not acquire or release its database lock (%s).",
            type(exc).__name__,
        )


async def _run_chat_cleanup_with_database_lock() -> None:
    from app.global_chat.router import purge_expired_messages

    engine = get_engine()
    try:
        if engine.dialect.name != "postgresql":
            async with get_session_factory()() as db:
                await purge_expired_messages(db)
            return
        async with engine.connect() as connection:
            acquired = await connection.scalar(
                text("SELECT pg_try_advisory_lock(:lock_key)"),
                {"lock_key": _CHAT_CLEANUP_ADVISORY_LOCK_KEY},
            )
            if not acquired:
                return
            try:
                async with get_session_factory()() as db:
                    removed = await purge_expired_messages(db)
                if removed:
                    logger.info("Global chat cleanup removed %s expired messages.", removed)
            finally:
                await connection.execute(
                    text("SELECT pg_advisory_unlock(:lock_key)"),
                    {"lock_key": _CHAT_CLEANUP_ADVISORY_LOCK_KEY},
                )
    except Exception as exc:
        logger.error("Global chat cleanup failed (%s); it will retry.", type(exc).__name__)


async def _run_subscriptions_sweep_with_database_lock() -> None:
    """Flip owners whose trial/paid window ended to past_due (so the paywall shows)
    and expire stale pending PIX charges."""
    from app.subscriptions.service import expire_retention_coupons, mark_due_past

    engine = get_engine()
    try:
        if engine.dialect.name != "postgresql":
            async with get_session_factory()() as db:
                await mark_due_past(db)
                await expire_retention_coupons(db)
                await db.commit()
            return
        async with engine.connect() as connection:
            acquired = await connection.scalar(
                text("SELECT pg_try_advisory_lock(:lock_key)"),
                {"lock_key": _SUBSCRIPTIONS_ADVISORY_LOCK_KEY},
            )
            if not acquired:
                return
            try:
                async with get_session_factory()() as db:
                    changed = await mark_due_past(db)
                    await expire_retention_coupons(db)
                    await db.commit()
                if changed:
                    logger.info("Subscription sweep: %s subscription(s) moved to past_due.", changed)
            finally:
                await connection.execute(
                    text("SELECT pg_advisory_unlock(:lock_key)"),
                    {"lock_key": _SUBSCRIPTIONS_ADVISORY_LOCK_KEY},
                )
    except Exception as exc:
        logger.error("Subscription sweep failed (%s); it will retry.", type(exc).__name__)


async def _run_scheduled_posts_with_database_lock() -> None:
    """Publish any due one-off scheduled posts/stories (feed + stories)."""
    from app.publications.scheduler import run_due_scheduled_posts

    engine = get_engine()
    try:
        if engine.dialect.name != "postgresql":
            await run_due_scheduled_posts()
            return
        async with engine.connect() as connection:
            acquired = await connection.scalar(
                text("SELECT pg_try_advisory_lock(:lock_key)"),
                {"lock_key": _SCHEDULED_POSTS_ADVISORY_LOCK_KEY},
            )
            if not acquired:
                return
            try:
                handled = await run_due_scheduled_posts()
                if handled:
                    logger.info("Scheduled publications: %s target(s) published this tick.", handled)
            finally:
                await connection.execute(
                    text("SELECT pg_advisory_unlock(:lock_key)"),
                    {"lock_key": _SCHEDULED_POSTS_ADVISORY_LOCK_KEY},
                )
    except Exception as exc:
        logger.error("Scheduled publications tick failed (%s); it will retry.", type(exc).__name__)


async def _run_x_loops_tick_with_database_lock() -> None:
    """Publish due X loop jobs. The x.scheduler manages its own advisory lock internally."""
    from app.x.scheduler import run_x_loop_scheduler_tick

    try:
        await run_x_loop_scheduler_tick()
    except Exception as exc:
        logger.error(
            "X loop scheduler tick failed before completion (%s); "
            "the next scheduled tick will retry.",
            type(exc).__name__,
        )


def create_scheduler() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        _run_tick_with_database_lock,
        trigger="interval",
        seconds=_LOOP_TICK_INTERVAL_SECONDS,
        id="flashpost-loop-and-token-worker",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=30,
    )
    scheduler.add_job(
        _run_insights_sync_with_database_lock,
        trigger="interval",
        hours=INSIGHTS_SYNC_HOURS,
        id="flashpost-insights-sync",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=600,
    )
    scheduler.add_job(
        _run_goals_tick_with_database_lock,
        trigger="interval",
        minutes=get_settings().daily_views_goal_check_minutes,
        id="flashpost-daily-views-goals",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=120,
    )
    scheduler.add_job(
        _run_bots_tick_with_database_lock,
        trigger="interval",
        seconds=_BOT_JOBS_INTERVAL_SECONDS,
        id="flashpost-telegram-bots",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=30,
    )
    scheduler.add_job(
        _run_shared_loops_sync_with_database_lock,
        trigger="interval",
        minutes=SHARED_LOOPS_SYNC_MINUTES,
        id="flashpost-shared-loops",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=300,
    )
    scheduler.add_job(
        _run_chat_cleanup_with_database_lock,
        trigger="interval",
        minutes=CHAT_CLEANUP_MINUTES,
        id="flashpost-global-chat-cleanup",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=300,
    )
    scheduler.add_job(
        _run_subscriptions_sweep_with_database_lock,
        trigger="interval",
        minutes=SUBSCRIPTIONS_SWEEP_MINUTES,
        id="flashpost-subscription-sweep",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=300,
    )
    scheduler.add_job(
        _run_scheduled_posts_with_database_lock,
        trigger="interval",
        seconds=_SCHEDULED_POSTS_INTERVAL_SECONDS,
        id="flashpost-scheduled-posts",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=60,
    )
    scheduler.add_job(
        _run_x_loops_tick_with_database_lock,
        trigger="interval",
        seconds=_LOOP_TICK_INTERVAL_SECONDS,
        id="flashpost-x-loops",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=30,
    )
    return scheduler
