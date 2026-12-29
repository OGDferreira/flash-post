"""Per-lead Pix rate-limit: at most 1 new Pix every 6 s, returning the existing one on rapid retaps."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import TgLead, TgOrder

from test_telegram_bots import _flow, _login, _send, _setup, _start, _tap, apis  # noqa: F401


@pytest.mark.anyio
async def test_rapid_double_click_generates_one_pix(client, db_session: AsyncSession, owner, apis) -> None:
    """Two rapid taps on the same plan produce exactly one Pix."""
    headers = await _login(client)
    bot, _ = await _setup(client, headers, _flow(welcome=[]))
    await _send(client, db_session, bot["id"], _start())

    await _send(client, db_session, bot["id"], _tap("plan:vip"))
    # Simulate a second tap within 6 s: last_pix_at is set, so the second call reuses the order.
    await _send(client, db_session, bot["id"], _tap("plan:vip"))

    assert len(apis.methods("pix.create")) == 1


@pytest.mark.anyio
async def test_tap_after_rate_limit_window_generates_new_pix(client, db_session: AsyncSession, owner, apis) -> None:
    """A tap more than 6 s after the last one may generate a new Pix."""
    headers = await _login(client)
    bot, _ = await _setup(client, headers, _flow(welcome=[]))
    await _send(client, db_session, bot["id"], _start())
    await _send(client, db_session, bot["id"], _tap("plan:vip"))
    assert len(apis.methods("pix.create")) == 1

    # Push last_pix_at back by 7 s to simulate time passing.
    lead = await db_session.scalar(select(TgLead).limit(1))
    lead.last_pix_at = datetime.now(timezone.utc) - timedelta(seconds=7)
    # Expire the existing pending order so a new Pix is generated.
    await db_session.execute(update(TgOrder).values(status="expired"))
    await db_session.commit()

    await db_session.refresh(lead)
    await _send(client, db_session, bot["id"], _tap("plan:vip"))
    assert len(apis.methods("pix.create")) == 2
