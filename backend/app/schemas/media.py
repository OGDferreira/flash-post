from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class InstagramMediaResponse(BaseModel):
    id: UUID
    filename: str
    mime_type: str
    media_type: Literal["image", "video"]
    size_bytes: int
    caption: str | None
    created_at: datetime
    locked: bool = False
    is_cover: bool = False
    cover_media_id: UUID | None = None
    # Included when storage can generate URLs cheaply (R2 public URL); null otherwise.
    preview_url: str | None = None


class InstagramMediaListResponse(BaseModel):
    can_manage: bool
    media: list[InstagramMediaResponse]
