__all__ = [
    "FileAccessLevel",
    "FileAccessRequestCreate",
    "FileAccessRequestListResponse",
    "FileAccessRequestResponse",
    "FileAccessReviewRequest",
    "FileAccessStatus",
    "FileVisibility",
    "FileVisibilityUpdateRequest",
    "UploadedFileListResponse",
    "UploadedFileResponse",
]

# import modules
from datetime import datetime
from pydantic import BaseModel, Field
from typing import Literal

FileVisibility = Literal["public", "authenticated", "private", "scoped"]
FileAccessLevel = Literal["read", "write"]
FileAccessStatus = Literal["pending", "approved", "rejected"]


class UploadedFileResponse(BaseModel):
    id: str
    uploader_id: str
    category: str
    storage_backend: str
    original_name: str
    mime_type: str
    extension: str
    size_bytes: int
    sha256: str
    visibility: FileVisibility
    ref_type: str | None = None
    ref_id: str | None = None
    is_executable: bool = False
    has_thumbnail: bool = False
    download_url: str
    stream_url: str | None = None
    thumbnail_url: str | None = None
    created_at: datetime
    updated_at: datetime


class UploadedFileListResponse(BaseModel):
    items: list[UploadedFileResponse] = Field(default_factory=list)
    total: int
    page: int
    page_size: int


class FileVisibilityUpdateRequest(BaseModel):
    visibility: FileVisibility
    ref_type: str | None = Field(default=None, max_length=64)
    ref_id: str | None = Field(default=None, max_length=64)


class FileAccessRequestCreate(BaseModel):
    permission: FileAccessLevel = "read"
    request_note: str = Field(default="", max_length=500)


class FileAccessReviewRequest(BaseModel):
    approve: bool
    permission: FileAccessLevel | None = None
    review_note: str = Field(default="", max_length=500)


class FileAccessRequestResponse(BaseModel):
    id: str
    file_id: str
    file_name: str = ""
    uploader_id: str = ""
    requester_id: str
    requester_email: str = ""
    permission: FileAccessLevel
    status: FileAccessStatus
    request_note: str = ""
    reviewer_id: str | None = None
    review_note: str = ""
    reviewed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class FileAccessRequestListResponse(BaseModel):
    items: list[FileAccessRequestResponse] = Field(default_factory=list)
    total: int
