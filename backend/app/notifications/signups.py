"""Push to the Super Admin whenever a new account waits for approval."""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import PlatformRole
from app.models import AppNotification, PushSubscription, User

logger = logging.getLogger(__name__)


async def notify_new_signup(db: AsyncSession, user: User, origin: str) -> None:
    """Best effort: a push failure must never undo a sign-up."""
    try:
        from app.bots import http
        from app.notifications.milestones import push_to
        from app.notifications.webpush import get_vapid_keys

        admins = list(await db.scalars(
            select(User).where(User.platform_role == PlatformRole.SUPER_ADMIN.value)
        ))
        if not admins:
            return

        title = "Novo cadastro aguardando aprovação"
        body = f"{user.full_name} ({origin}) quer acessar o Flash."

        # Persistent in-app notification so the admin sees it even if push fails.
        for admin in admins:
            db.add(AppNotification(
                user_id=admin.id,
                kind="cadastro",
                title=title,
                body=body,
                url="/admin/users",
            ))
        await db.flush()

        subscriptions: list[PushSubscription] = []
        seen: set[str] = set()
        admin_ids = {a.id for a in admins}
        for subscription in await db.scalars(
            select(PushSubscription).where(PushSubscription.user_id.in_(admin_ids))
        ):
            if subscription.endpoint not in seen:
                seen.add(subscription.endpoint)
                subscriptions.append(subscription)

        if subscriptions:
            tag = f"signup-{user.id.hex[:24]}"
            keys = await get_vapid_keys(db)
            async with http.client(10.0) as session:
                await push_to(
                    db,
                    subscriptions,
                    {"title": title, "body": body, "url": "/admin/users", "tag": tag},
                    keys,
                    session,
                    tag,
                )
        await db.commit()
    except Exception:
        logger.exception("New sign-up push notification failed")
