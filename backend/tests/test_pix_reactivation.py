"""Pix expiration: auto-reactivation is disabled; expiry always shows the manual-regen button."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.bots import engine
from app.models import TgJob, TgOrder

from test_telegram_bots import _flow, _login, _send, _setup, _start, _tap, apis  # noqa: F401


async def _expire_due(db: AsyncSession) -> None:
    await db.execute(
        update(TgJob).where(TgJob.kind == "expire_order", TgJob.status == "pending")
        .values(run_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    )
    await db.commit()
    await engine.run_due_jobs(db)


def _payment(**over) -> dict:
    base = {"expiration_minutes": 15}
    base.update(over)
    return base


@pytest.mark.anyio
async def test_expiry_always_shows_manual_button(client, db_session: AsyncSession, owner, apis) -> None:
    """Pix expiry never auto-generates a new one; always shows the manual regen button."""
    headers = await _login(client)
    bot, _ = await _setup(client, headers, _flow(welcome=[], payment=_payment()))
    await _send(client, db_session, bot["id"], _start())
    await _send(client, db_session, bot["id"], _tap("plan:vip"))
    assert len(apis.methods("pix.create")) == 1

    await _expire_due(db_session)
    assert len(apis.methods("pix.create")) == 1  # no auto-regeneration
    last = apis.methods("sendMessage")[-1]
    assert "Gerar novo Pix" in last["reply_markup"]["inline_keyboard"][0][0]["text"]


@pytest.mark.anyio
async def test_expiry_twice_still_no_auto_regen(client, db_session: AsyncSession, owner, apis) -> None:
    """Even with reactivation settings present, expiry never auto-generates."""
    headers = await _login(client)
    bot, _ = await _setup(
        client, headers,
        _flow(welcome=[], payment=_payment(reactivation_enabled=True, reactivation_limit=0,
                                           reactivation_text="Venceu.")),
    )
    await _send(client, db_session, bot["id"], _start())
    await _send(client, db_session, bot["id"], _tap("plan:vip"))

    for _ in range(3):
        await _expire_due(db_session)
        assert len(apis.methods("pix.create")) == 1  # stays at 1 every time
        last = apis.methods("sendMessage")[-1]
        assert "Gerar novo Pix" in last["reply_markup"]["inline_keyboard"][0][0]["text"]
        # Manually generate a new Pix so the next expiry has something to expire.
        await _send(client, db_session, bot["id"], _tap("plan:vip"))
