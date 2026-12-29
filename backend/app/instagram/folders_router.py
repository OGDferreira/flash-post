import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select, update

from app.auth.dependencies import DbSession, OwnerAccess, OwnerOrCollaboratorAccess, require_csrf
from app.instagram.folder_automation import join_auto_loops, normalize_prefixes
from app.models import InstagramAccount, InstagramProfileFolder, User
from app.schemas.instagram_folders import (
    InstagramProfileFolderAccount,
    InstagramProfileFolderAccountsRequest,
    InstagramProfileFolderAccountsPage,
    InstagramProfileFolderAssignRequest,
    InstagramProfileFolderCreateRequest,
    InstagramProfileFolderResponse,
    InstagramProfileFoldersResponse,
    InstagramProfileFolderUpdateRequest,
)

router = APIRouter(prefix="/api/instagram/folders", tags=["Instagram profile folders"])


def _utc_datetime(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


async def _connector_names(db: DbSession, accounts) -> dict[uuid.UUID, str]:
    ids = {account.connected_by_user_id for account in accounts if account.connected_by_user_id}
    if not ids:
        return {}
    rows = await db.execute(select(User.id, User.nickname, User.full_name).where(User.id.in_(ids)))
    return {user_id: nickname or full_name for user_id, nickname, full_name in rows.all()}


def _account_response(
    account: InstagramAccount, names: dict[uuid.UUID, str] | None = None
) -> InstagramProfileFolderAccount:
    return InstagramProfileFolderAccount(
        connected_by_name=(names or {}).get(account.connected_by_user_id)
        if account.connected_by_user_id
        else None,
        id=account.id,
        profile_folder_id=account.profile_folder_id,
        username=account.username,
        profile_picture_url=account.profile_picture_url,
        status=account.status,
        connected_at=_utc_datetime(account.connected_at),
        error_at=_utc_datetime(account.error_at) if account.error_at else None,
    )


async def _folder_response(
    folder: InstagramProfileFolder,
    db: DbSession,
    include_accounts: bool = True,
) -> InstagramProfileFolderResponse:
    account_query = select(InstagramAccount).where(
        InstagramAccount.workspace_id == folder.workspace_id,
        InstagramAccount.profile_folder_id == folder.id,
        InstagramAccount.status == "connected",
        InstagramAccount.encrypted_access_token.is_not(None),
        InstagramAccount.token_expires_at > datetime.now(timezone.utc),
    )
    if include_accounts:
        accounts = (
            await db.scalars(account_query.order_by(InstagramAccount.username))
        ).all()
        names = await _connector_names(db, accounts)
        account_count = len(accounts)
    else:
        accounts = []
        names = {}
        account_count = await db.scalar(
            select(func.count()).select_from(account_query.subquery())
        ) or 0
    created_at = _utc_datetime(folder.created_at)
    return InstagramProfileFolderResponse(
        id=folder.id,
        name=folder.name,
        color=folder.color,
        created_at=created_at,
        auto_prefixes=list(folder.auto_prefixes or []),
        auto_enabled=folder.auto_enabled,
        account_count=account_count,
        accounts=[_account_response(account, names) for account in accounts],
    )


async def _workspace_folder(
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID,
    db: DbSession,
) -> InstagramProfileFolder | None:
    return await db.scalar(
        select(InstagramProfileFolder).where(
            InstagramProfileFolder.id == folder_id,
            InstagramProfileFolder.workspace_id == workspace_id,
        )
    )


@router.get("", response_model=InstagramProfileFoldersResponse)
async def list_profile_folders(
    access: OwnerOrCollaboratorAccess,
    db: DbSession,
    include_accounts: bool = True,
) -> InstagramProfileFoldersResponse:
    folders = (
        await db.scalars(
            select(InstagramProfileFolder)
            .where(InstagramProfileFolder.workspace_id == access.workspace.id)
            .order_by(InstagramProfileFolder.name, InstagramProfileFolder.id)
        )
    ).all()
    account_query = select(InstagramAccount).where(
        InstagramAccount.workspace_id == access.workspace.id,
        InstagramAccount.status == "connected",
        InstagramAccount.encrypted_access_token.is_not(None),
        InstagramAccount.token_expires_at > datetime.now(timezone.utc),
    )
    if include_accounts:
        accounts = (
            await db.scalars(account_query.order_by(InstagramAccount.username))
        ).all()
        names = await _connector_names(db, accounts)
        counts = {}
        accounts_count = len(accounts)
        unassigned_count = sum(
            account.profile_folder_id is None for account in accounts
        )
    else:
        accounts = []
        names = {}
        count_rows = await db.execute(
            select(InstagramAccount.profile_folder_id, func.count())
            .where(
                InstagramAccount.workspace_id == access.workspace.id,
                InstagramAccount.status == "connected",
                InstagramAccount.encrypted_access_token.is_not(None),
                InstagramAccount.token_expires_at > datetime.now(timezone.utc),
            )
            .group_by(InstagramAccount.profile_folder_id)
        )
        counts = {folder_id: count for folder_id, count in count_rows.all()}
        accounts_count = sum(counts.values())
        unassigned_count = counts.get(None, 0)
    return InstagramProfileFoldersResponse(
        folders=[
            await _folder_response(folder, db, include_accounts=include_accounts)
            if include_accounts
            else InstagramProfileFolderResponse(
                id=folder.id,
                name=folder.name,
                color=folder.color,
                created_at=_utc_datetime(folder.created_at),
                auto_prefixes=list(folder.auto_prefixes or []),
                auto_enabled=folder.auto_enabled,
                account_count=counts.get(folder.id, 0),
                accounts=[],
            )
            for folder in folders
        ],
        accounts=[_account_response(account, names) for account in accounts],
        accounts_count=accounts_count,
        unassigned_count=unassigned_count,
    )


@router.get("/stats")
async def profile_folder_stats(access: OwnerOrCollaboratorAccess, db: DbSession) -> dict:
    """Per folder: views today and in the last 7 days (Meta's daily views of its connected
    accounts) and its best account over those 7 days."""
    from datetime import timedelta

    from app.core.time import local_date, utc_now
    from app.models import InstagramAccountDailyViews

    today = local_date(utc_now())
    first = today - timedelta(days=6)
    rows = (await db.execute(
        select(
            InstagramAccount.profile_folder_id, InstagramAccount.id, InstagramAccount.username,
            InstagramAccount.profile_picture_url, InstagramAccountDailyViews.day, InstagramAccountDailyViews.views,
        )
        .join(InstagramAccountDailyViews, InstagramAccountDailyViews.account_id == InstagramAccount.id)
        .where(
            InstagramAccount.workspace_id == access.workspace.id,
            InstagramAccount.profile_folder_id.is_not(None),
            InstagramAccount.status == "connected",
            InstagramAccountDailyViews.day >= first,
            InstagramAccountDailyViews.day <= today,
        )
    )).all()
    folders: dict[str, dict] = {}
    per_account: dict[uuid.UUID, dict] = {}
    for folder_id, account_id, username, picture, day, views in rows:
        entry = folders.setdefault(str(folder_id), {"views_today": 0, "views_7d": 0, "top_account": None})
        views = int(views or 0)
        entry["views_7d"] += views
        if day == today:
            entry["views_today"] += views
        account = per_account.setdefault(account_id, {"folder": str(folder_id), "username": username,
                                                      "profile_picture_url": picture, "views_7d": 0})
        account["views_7d"] += views
    for account in per_account.values():
        entry = folders[account["folder"]]
        best = entry["top_account"]
        if account["views_7d"] > 0 and (best is None or account["views_7d"] > best["views_7d"]):
            entry["top_account"] = {key: account[key] for key in ("username", "profile_picture_url", "views_7d")}
    return {"days": 7, "folders": folders}


@router.get("/accounts", response_model=InstagramProfileFolderAccountsPage)
async def list_profile_folder_accounts(
    access: OwnerOrCollaboratorAccess,
    db: DbSession,
    folder_id: uuid.UUID | None = None,
    unassigned: bool = False,
    search: str | None = Query(default=None, max_length=80),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=1000),
) -> InstagramProfileFolderAccountsPage:
    if folder_id is not None and unassigned:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Escolha uma pasta ou as contas sem pasta, não ambos.",
        )
    query = select(InstagramAccount).where(
        InstagramAccount.workspace_id == access.workspace.id,
        InstagramAccount.status == "connected",
        InstagramAccount.encrypted_access_token.is_not(None),
        InstagramAccount.token_expires_at > datetime.now(timezone.utc),
    )
    if folder_id is not None:
        query = query.where(InstagramAccount.profile_folder_id == folder_id)
    elif unassigned:
        query = query.where(InstagramAccount.profile_folder_id.is_(None))
    normalized_search = (search or "").strip()
    if normalized_search:
        query = query.where(InstagramAccount.username.ilike(f"%{normalized_search}%"))
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    accounts = (
        await db.scalars(
            query.order_by(InstagramAccount.username)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    names = await _connector_names(db, accounts)
    return InstagramProfileFolderAccountsPage(
        accounts=[_account_response(account, names) for account in accounts],
        total=total,
        offset=offset,
        limit=limit,
    )


@router.patch(
    "/accounts/{account_id}/folder",
    response_model=InstagramProfileFolderAccount,
    dependencies=[Depends(require_csrf)],
)
async def assign_profile_folder(
    account_id: uuid.UUID,
    payload: InstagramProfileFolderAssignRequest,
    access: OwnerAccess,
    db: DbSession,
) -> InstagramProfileFolderAccount:
    account = await db.scalar(
        select(InstagramAccount).where(
            InstagramAccount.id == account_id,
            InstagramAccount.workspace_id == access.workspace.id,
            InstagramAccount.status == "connected",
            InstagramAccount.encrypted_access_token.is_not(None),
            InstagramAccount.token_expires_at > datetime.now(timezone.utc),
        )
    )
    if account is None:
        raise HTTPException(status_code=404, detail="Conta conectada não encontrada.")
    if payload.folder_id is not None:
        folder = await _workspace_folder(access.workspace.id, payload.folder_id, db)
        if folder is None:
            raise HTTPException(status_code=404, detail="Pasta não encontrada.")
    account.profile_folder_id = payload.folder_id
    if payload.folder_id is not None:
        await join_auto_loops(
            db,
            access.workspace.id,
            payload.folder_id,
            [account],
            datetime.now(timezone.utc),
        )
    await db.commit()
    await db.refresh(account)
    names = await _connector_names(db, [account])
    return _account_response(account, names)


@router.post(
    "",
    response_model=InstagramProfileFolderResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
)
async def create_profile_folder(
    payload: InstagramProfileFolderCreateRequest,
    access: OwnerAccess,
    db: DbSession,
) -> InstagramProfileFolderResponse:
    existing = await db.scalar(
        select(InstagramProfileFolder.id).where(
            InstagramProfileFolder.workspace_id == access.workspace.id,
            InstagramProfileFolder.name == payload.name,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Já existe uma pasta com esse nome.",
        )
    folder = InstagramProfileFolder(
        workspace_id=access.workspace.id,
        name=payload.name,
        color=payload.color,
        auto_prefixes=normalize_prefixes(payload.auto_prefixes),
        auto_enabled=payload.auto_enabled,
    )
    db.add(folder)
    await db.commit()
    await db.refresh(folder)
    return await _folder_response(folder, db)


@router.patch(
    "/{folder_id}",
    response_model=InstagramProfileFolderResponse,
    dependencies=[Depends(require_csrf)],
)
async def update_profile_folder(
    folder_id: uuid.UUID,
    payload: InstagramProfileFolderUpdateRequest,
    access: OwnerAccess,
    db: DbSession,
) -> InstagramProfileFolderResponse:
    folder = await _workspace_folder(access.workspace.id, folder_id, db)
    if folder is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pasta não encontrada.")
    duplicate = await db.scalar(
        select(InstagramProfileFolder.id).where(
            InstagramProfileFolder.workspace_id == access.workspace.id,
            InstagramProfileFolder.name == payload.name,
            InstagramProfileFolder.id != folder.id,
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Já existe uma pasta com esse nome.",
        )
    folder.name = payload.name
    folder.color = payload.color
    folder.auto_prefixes = normalize_prefixes(payload.auto_prefixes)
    folder.auto_enabled = payload.auto_enabled
    await db.commit()
    await db.refresh(folder)
    return await _folder_response(folder, db)


@router.put(
    "/{folder_id}/accounts",
    response_model=InstagramProfileFolderResponse,
    dependencies=[Depends(require_csrf)],
)
async def update_profile_folder_accounts(
    folder_id: uuid.UUID,
    payload: InstagramProfileFolderAccountsRequest,
    access: OwnerAccess,
    db: DbSession,
) -> InstagramProfileFolderResponse:
    folder = await _workspace_folder(access.workspace.id, folder_id, db)
    if folder is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pasta não encontrada.")
    valid_account_ids = set(
        (
            await db.scalars(
                select(InstagramAccount.id).where(
                    InstagramAccount.workspace_id == access.workspace.id,
                    InstagramAccount.id.in_(payload.account_ids),
                    InstagramAccount.status == "connected",
                    InstagramAccount.encrypted_access_token.is_not(None),
                    InstagramAccount.token_expires_at > datetime.now(timezone.utc),
                )
            )
        ).all()
    ) if payload.account_ids else set()
    if valid_account_ids != set(payload.account_ids):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Uma ou mais contas não pertencem a este workspace.",
        )
    if payload.account_ids:
        await db.execute(
            update(InstagramAccount)
            .where(
                InstagramAccount.workspace_id == access.workspace.id,
                InstagramAccount.profile_folder_id == folder.id,
            )
            .values(profile_folder_id=None)
        )
        await db.execute(
            update(InstagramAccount)
            .where(
                InstagramAccount.workspace_id == access.workspace.id,
                InstagramAccount.id.in_(payload.account_ids),
            )
            .values(profile_folder_id=folder.id)
        )
    else:
        await db.execute(
            update(InstagramAccount)
            .where(
                InstagramAccount.workspace_id == access.workspace.id,
                InstagramAccount.profile_folder_id == folder.id,
            )
            .values(profile_folder_id=None)
        )
    # Loops that watch this folder pick up the accounts that were just filed.
    if payload.account_ids:
        filed = (
            await db.scalars(
                select(InstagramAccount).where(
                    InstagramAccount.workspace_id == access.workspace.id,
                    InstagramAccount.id.in_(payload.account_ids),
                )
            )
        ).all()
        await join_auto_loops(db, access.workspace.id, folder.id, list(filed), datetime.now(timezone.utc))
    await db.commit()
    await db.refresh(folder)
    return await _folder_response(folder, db)


@router.delete(
    "/{folder_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_csrf)],
)
async def delete_profile_folder(
    folder_id: uuid.UUID,
    access: OwnerAccess,
    db: DbSession,
) -> None:
    folder = await _workspace_folder(access.workspace.id, folder_id, db)
    if folder is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pasta não encontrada.")
    await db.execute(
        update(InstagramAccount)
        .where(
            InstagramAccount.workspace_id == access.workspace.id,
            InstagramAccount.profile_folder_id == folder.id,
        )
        .values(profile_folder_id=None)
    )
    await db.delete(folder)
    await db.commit()
