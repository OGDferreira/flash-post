"""X profile folders — group X accounts for multi-account operations."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.auth.dependencies import DbSession, OwnerAccess, require_csrf
from app.models import XAccount, XProfileFolder

router = APIRouter(prefix="/api/x/folders", tags=["X folders"])


class FolderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class FolderUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=80)


@router.get("")
async def list_folders(db: DbSession, owner: OwnerAccess) -> dict:
    folders = (
        await db.scalars(
            select(XProfileFolder)
            .where(XProfileFolder.workspace_id == owner.workspace.id)
            .order_by(XProfileFolder.name)
        )
    ).all()
    return {"folders": [_folder_response(f) for f in folders]}


@router.post("")
async def create_folder(
    body: FolderCreate,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    folder = XProfileFolder(
        workspace_id=owner.workspace.id,
        name=body.name,
    )
    db.add(folder)
    await db.commit()
    await db.refresh(folder)
    return _folder_response(folder)


@router.put("/{folder_id}")
async def update_folder(
    folder_id: uuid.UUID,
    body: FolderUpdate,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    folder = await _get_owned_folder(db, folder_id, owner.workspace.id)
    folder.name = body.name
    await db.commit()
    return _folder_response(folder)


@router.delete("/{folder_id}")
async def delete_folder(
    folder_id: uuid.UUID,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    folder = await _get_owned_folder(db, folder_id, owner.workspace.id)
    # Unassign accounts
    accounts = (
        await db.scalars(
            select(XAccount).where(
                XAccount.workspace_id == owner.workspace.id,
                XAccount.folder_id == folder_id,
            )
        )
    ).all()
    for account in accounts:
        account.folder_id = None
    await db.delete(folder)
    await db.commit()
    return {"ok": True}


@router.post("/{folder_id}/accounts/{account_id}")
async def add_account_to_folder(
    folder_id: uuid.UUID,
    account_id: uuid.UUID,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    folder = await _get_owned_folder(db, folder_id, owner.workspace.id)
    account = await db.get(XAccount, account_id)
    if account is None or account.workspace_id != owner.workspace.id:
        raise HTTPException(status_code=404, detail="X account not found.")
    account.folder_id = folder.id
    account.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return {"ok": True}


@router.delete("/{folder_id}/accounts/{account_id}")
async def remove_account_from_folder(
    folder_id: uuid.UUID,
    account_id: uuid.UUID,
    db: DbSession,
    owner: OwnerAccess,
    _csrf=Depends(require_csrf),
) -> dict:
    account = await db.get(XAccount, account_id)
    if account is None or account.workspace_id != owner.workspace.id:
        raise HTTPException(status_code=404, detail="X account not found.")
    if str(account.folder_id) != str(folder_id):
        raise HTTPException(status_code=400, detail="Account is not in this folder.")
    account.folder_id = None
    account.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return {"ok": True}


async def _get_owned_folder(db, folder_id: uuid.UUID, workspace_id: uuid.UUID) -> XProfileFolder:
    folder = await db.get(XProfileFolder, folder_id)
    if folder is None or folder.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="X folder not found.")
    return folder


def _folder_response(folder: XProfileFolder) -> dict:
    return {
        "id": str(folder.id),
        "name": folder.name,
        "created_at": folder.created_at.isoformat() if folder.created_at else None,
    }
