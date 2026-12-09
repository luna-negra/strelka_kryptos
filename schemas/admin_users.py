# import modules
from enum import Enum
from pydantic import BaseModel, Field
from schemas.users import UserProfileResponse


class AdminUserResponse(UserProfileResponse):
    failed_access: int = 0
    max_fail: int = 5
    is_deleted: bool = False


class AdminUserListResponse(BaseModel):
    items: list[AdminUserResponse]
    total: int
    limit: int
    offset: int


class AdminUserKpisResponse(BaseModel):
    total: int = 0
    inactive: int = 0
    deleted: int = 0


class AdminUpdatePermissionsRequest(BaseModel):
    role: str | None = Field(default=None, min_length=1, max_length=32)
    permissions: list[str] | None = None


class AdminUpdateStatusRequest(BaseModel):
    is_active: bool
    reset_failed_access: bool = True


class AdminRevokeTokensResponse(BaseModel):
    user_id: str
    revoked_count: int


class AdminUserBulkAction(str, Enum):
    ACTIVATE = "activate"
    DEACTIVATE = "deactivate"
    DELETE = "delete"
    RECOVER = "recover"


class AdminUserBulkSkippedItem(BaseModel):
    user_id: str
    reason: str


class AdminUserBulkActionRequest(BaseModel):
    action: AdminUserBulkAction
    user_ids: list[str] = Field(min_length=1, max_length=200)


class AdminUserBulkActionResponse(BaseModel):
    action: AdminUserBulkAction
    requested_count: int
    updated_count: int
    skipped_count: int
    updated_ids: list[str] = Field(default_factory=list)
    skipped_items: list[AdminUserBulkSkippedItem] = Field(default_factory=list)
