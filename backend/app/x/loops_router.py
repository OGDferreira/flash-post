"""X loops — recurring multi-account tweet publishing."""
import json
import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.auth.dependencies import DbSession, OwnerAccess, require_csrf
from app.models import (
    XAccount,
    XLoop,
    XLoopAccount,
    XLoopAccountState,
    XLoopMedia,
    XMedia,
    XPublicationJob,
)

router = APIRouter(prefix="/api/x/loops", tags=["X loops"])


class LoopCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = None
    interval_min_minutes: int = Field(ge=1)
    interval_max_minutes: int = Field(ge=1)
    daily_limit_per_account: int = Field(default=17, ge=1, le=1000)


class LoopUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    interval_min_minutes: int | None = Field(default=None, ge=1)
    interval_max_minutes: int | None = Field(default=None, ge=1)
    daily_limit_per_account: int | None = Field(default=None, ge=1, le=1000)
    status: str | None = None


@router.get("")
async def list_loops(db: DbSession, owner: OwnerAccess) -> dict:
    loops = (
        await db.scalars(
            select(XLoop)
            .where(XLoop.workspace_id == owner.workspace.id)
            .order_by(XLoop.created_at.desc())
        )
    ).all()
    result = []
    for loop in loops:
        # Count associated accounts
        account_count = await db.scalar(
            select(func.count()).where(XLoopAccount.loop_id == loop.id)
        )
        # Count media
        media_count = await db.scalar(
            select(func.count()).where(XLoopMedia.loop_id == loop.id)
        )
        # Count confirmed publications
        confirmed_count = await db.scalar(
            select(func.count()).where(
                XPublicationJob.loop_id == loop.id,
                XPublicationJob.status == "confirmed",
            )
        )
        result.append({
            **_loop_base(loop),
            "account_count": account_count or 0,
            "media_count": media_count or 0,
            "confirmed_publications": confirmed_count or 0,
        })
    return {"loops": result}


@router.post("")
async def create_loop(
    body: LoopCreate,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    if body.interval_max_minutes < body.interval_min_minutes:
        raise HTTPException(status_code=422, detail="interval_max_minutes must be >= interval_min_minutes.")
    loop = XLoop(
        workspace_id=owner.workspace.id,
        name=body.name,
        description=body.description,
        interval_min_minutes=body.interval_min_minutes,
        interval_max_minutes=body.interval_max_minutes,
        daily_limit_per_account=body.daily_limit_per_account,
        status="active",
    )
    db.add(loop)
    await db.commit()
    await db.refresh(loop)
    return _loop_base(loop)


@router.get("/{loop_id}")
async def get_loop(
    loop_id: uuid.UUID,
    db: DbSession,
    owner: OwnerAccess,
) -> dict:
    loop = await _get_owned_loop(db, loop_id, owner.workspace.id)
    # Fetch accounts
    account_ids_rows = (
        await db.scalars(
            select(XLoopAccount.account_id).where(XLoopAccount.loop_id == loop.id)
        )
    ).all()
    # Fetch media
    media_rows = (
        await db.scalars(
            select(XLoopMedia)
            .where(XLoopMedia.loop_id == loop.id)
            .order_by(XLoopMedia.position)
        )
    ).all()
    confirmed_count = await db.scalar(
        select(func.count()).where(
            XPublicationJob.loop_id == loop.id,
            XPublicationJob.status == "confirmed",
        )
    )
    return {
        **_loop_base(loop),
        "account_ids": [str(r) for r in account_ids_rows],
        "media": [{"id": str(m.media_id), "position": m.position} for m in media_rows],
        "confirmed_publications": confirmed_count or 0,
    }


@router.patch("/{loop_id}")
async def update_loop(
    loop_id: uuid.UUID,
    body: LoopUpdate,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    loop = await _get_owned_loop(db, loop_id, owner.workspace.id)
    if body.name is not None:
        loop.name = body.name
    if body.description is not None:
        loop.description = body.description
    if body.interval_min_minutes is not None:
        loop.interval_min_minutes = body.interval_min_minutes
    if body.interval_max_minutes is not None:
        loop.interval_max_minutes = body.interval_max_minutes
    if body.daily_limit_per_account is not None:
        loop.daily_limit_per_account = body.daily_limit_per_account
    if body.status in ("active", "paused"):
        loop.status = body.status
    loop.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return _loop_base(loop)


@router.delete("/{loop_id}")
async def delete_loop(
    loop_id: uuid.UUID,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    loop = await _get_owned_loop(db, loop_id, owner.workspace.id)
    await db.delete(loop)
    await db.commit()
    return {"ok": True}


@router.post("/{loop_id}/accounts/{account_id}")
async def add_account_to_loop(
    loop_id: uuid.UUID,
    account_id: uuid.UUID,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    loop = await _get_owned_loop(db, loop_id, owner.workspace.id)
    account = await db.get(XAccount, account_id)
    if account is None or account.workspace_id != owner.workspace.id:
        raise HTTPException(status_code=404, detail="X account not found.")
    existing = await db.scalar(
        select(XLoopAccount).where(
            XLoopAccount.loop_id == loop.id, XLoopAccount.account_id == account_id
        )
    )
    if existing:
        return {"ok": True}
    db.add(XLoopAccount(loop_id=loop.id, account_id=account_id))
    await db.commit()
    return {"ok": True}


@router.delete("/{loop_id}/accounts/{account_id}")
async def remove_account_from_loop(
    loop_id: uuid.UUID,
    account_id: uuid.UUID,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    loop = await _get_owned_loop(db, loop_id, owner.workspace.id)
    link = await db.scalar(
        select(XLoopAccount).where(
            XLoopAccount.loop_id == loop.id, XLoopAccount.account_id == account_id
        )
    )
    if link:
        await db.delete(link)
        await db.commit()
    return {"ok": True}


@router.post("/{loop_id}/media")
async def add_media_to_loop(
    loop_id: uuid.UUID,
    body: dict,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    loop = await _get_owned_loop(db, loop_id, owner.workspace.id)
    media_id = uuid.UUID(body["media_id"])
    media = await db.get(XMedia, media_id)
    if media is None or media.workspace_id != owner.workspace.id:
        raise HTTPException(status_code=404, detail="X media not found.")
    # Next position
    max_pos = await db.scalar(
        select(func.coalesce(func.max(XLoopMedia.position), -1)).where(XLoopMedia.loop_id == loop.id)
    )
    db.add(XLoopMedia(loop_id=loop.id, media_id=media_id, position=(max_pos or 0) + 1))
    await db.commit()
    return {"ok": True}


@router.delete("/{loop_id}/media/{media_id}")
async def remove_media_from_loop(
    loop_id: uuid.UUID,
    media_id: uuid.UUID,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    loop = await _get_owned_loop(db, loop_id, owner.workspace.id)
    link = await db.scalar(
        select(XLoopMedia).where(
            XLoopMedia.loop_id == loop.id, XLoopMedia.media_id == media_id
        )
    )
    if link:
        await db.delete(link)
        await db.commit()
    return {"ok": True}


async def _get_owned_loop(db, loop_id: uuid.UUID, workspace_id: uuid.UUID) -> XLoop:
    loop = await db.get(XLoop, loop_id)
    if loop is None or loop.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="X loop not found.")
    return loop


def _loop_base(loop: XLoop) -> dict:
    return {
        "id": str(loop.id),
        "name": loop.name,
        "description": loop.description,
        "interval_min_minutes": loop.interval_min_minutes,
        "interval_max_minutes": loop.interval_max_minutes,
        "daily_limit_per_account": loop.daily_limit_per_account,
        "status": loop.status,
        "next_run_at": loop.next_run_at.isoformat() if loop.next_run_at else None,
        "last_run_at": loop.last_run_at.isoformat() if loop.last_run_at else None,
        "created_at": loop.created_at.isoformat() if loop.created_at else None,
    }
