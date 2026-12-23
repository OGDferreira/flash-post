"""X one-off scheduled publications and history."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.auth.dependencies import DbSession, OwnerAccess, require_csrf
from app.models import XAccount, XScheduledPost, XScheduledPostTarget
from app.models.x_scheduled_post import (
    POST_CANCELLED,
    POST_PENDING,
    TARGET_CANCELLED,
    TARGET_QUEUED,
)

router = APIRouter(prefix="/api/x/publications", tags=["X publications"])


class PublicationCreate(BaseModel):
    tweet_text: str | None = Field(default=None, max_length=4096)
    thread_config: str | None = None
    scheduled_at: datetime
    account_ids: list[uuid.UUID] = Field(min_length=1)


class PublicationReschedule(BaseModel):
    scheduled_at: datetime


@router.get("")
async def list_publications(
    db: DbSession,
    owner: OwnerAccess,
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    q = select(XScheduledPost).where(XScheduledPost.workspace_id == owner.workspace.id)
    if status:
        q = q.where(XScheduledPost.status == status)
    q = q.order_by(XScheduledPost.scheduled_at.asc()).limit(limit)
    posts = (await db.scalars(q)).all()
    result = []
    for post in posts:
        targets = (
            await db.scalars(
                select(XScheduledPostTarget).where(XScheduledPostTarget.post_id == post.id)
            )
        ).all()
        result.append({**_post_response(post), "targets": [_target_response(t) for t in targets]})
    return {"publications": result, "total": len(result)}


@router.post("")
async def create_publication(
    body: PublicationCreate,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    if not body.tweet_text and not body.thread_config:
        raise HTTPException(status_code=422, detail="Provide tweet_text or thread_config.")

    # Validate accounts
    for account_id in body.account_ids:
        account = await db.get(XAccount, account_id)
        if account is None or account.workspace_id != owner.workspace.id:
            raise HTTPException(status_code=404, detail=f"X account {account_id} not found.")

    post = XScheduledPost(
        workspace_id=owner.workspace.id,
        tweet_text=body.tweet_text,
        thread_config=body.thread_config,
        scheduled_at=body.scheduled_at,
        status=POST_PENDING,
        created_by_user_id=owner.user.id,
    )
    db.add(post)
    await db.flush()

    for account_id in body.account_ids:
        db.add(XScheduledPostTarget(post_id=post.id, account_id=account_id, status=TARGET_QUEUED))

    await db.commit()
    await db.refresh(post)
    return _post_response(post)


@router.delete("/{post_id}")
async def cancel_publication(
    post_id: uuid.UUID,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    post = await _get_owned_post(db, post_id, owner.workspace.id)
    if post.status not in (POST_PENDING,):
        raise HTTPException(status_code=400, detail="Only pending publications can be cancelled.")
    post.status = POST_CANCELLED
    post.updated_at = datetime.now(timezone.utc)
    targets = (
        await db.scalars(
            select(XScheduledPostTarget).where(
                XScheduledPostTarget.post_id == post.id,
                XScheduledPostTarget.status == TARGET_QUEUED,
            )
        )
    ).all()
    for t in targets:
        t.status = TARGET_CANCELLED
    await db.commit()
    return {"ok": True}


@router.patch("/{post_id}/reschedule")
async def reschedule_publication(
    post_id: uuid.UUID,
    body: PublicationReschedule,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    post = await _get_owned_post(db, post_id, owner.workspace.id)
    if post.status != POST_PENDING:
        raise HTTPException(status_code=400, detail="Only pending publications can be rescheduled.")
    post.scheduled_at = body.scheduled_at
    post.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return _post_response(post)


async def _get_owned_post(db, post_id: uuid.UUID, workspace_id: uuid.UUID) -> XScheduledPost:
    post = await db.get(XScheduledPost, post_id)
    if post is None or post.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Publication not found.")
    return post


def _post_response(post: XScheduledPost) -> dict:
    return {
        "id": str(post.id),
        "tweet_text": post.tweet_text,
        "thread_config": post.thread_config,
        "scheduled_at": post.scheduled_at.isoformat() if post.scheduled_at else None,
        "status": post.status,
        "created_at": post.created_at.isoformat() if post.created_at else None,
    }


def _target_response(target: XScheduledPostTarget) -> dict:
    return {
        "id": str(target.id),
        "account_id": str(target.account_id),
        "status": target.status,
        "tweet_id": target.tweet_id,
        "error_message": target.error_message,
        "published_at": target.published_at.isoformat() if target.published_at else None,
    }
