# import modules
import re

from datetime import datetime
from pydantic import BaseModel, Field, field_validator

_ROLE_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")


def _dedupe_str_list(values: list[str] | None) -> list[str]:
    if not values:
        return []
    return list(dict.fromkeys(str(item).strip() for item in values if str(item).strip()))


def _validate_role_name(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Role name must not be empty.")
    if len(cleaned) > 32:
        raise ValueError("Role name must be at most 32 characters long.")
    if not _ROLE_NAME_RE.match(cleaned):
        raise ValueError("Role name may only contain letters, digits, hyphens, and underscores.")
    return cleaned


class RoleResponse(BaseModel):
    id: str = Field(..., title="ID")
    name: str = Field(..., title="역할")
    description: str = Field(default="", title="설명")
    default_permissions: list[str] = Field(default_factory=list, title="기본 권한")
    is_system: bool = Field(default=False, title="구분")
    user_count: int = Field(default=0, title="소속 회원")
    created_at: datetime = Field(..., title="생성일")
    updated_at: datetime = Field(..., title="수정일")


class RoleListResponse(BaseModel):
    items: list[RoleResponse]
    total: int


class RoleCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=32)
    description: str = Field(default="", max_length=255)
    default_permissions: list[str] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return _validate_role_name(v)

    @field_validator("description")
    @classmethod
    def normalize_description(cls, v: str) -> str:
        return v.strip()

    @field_validator("default_permissions")
    @classmethod
    def normalize_default_permissions(cls, v: list[str]) -> list[str]:
        return _dedupe_str_list(v)


class RoleUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=32)
    description: str | None = Field(default=None, max_length=255)
    default_permissions: list[str] | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_role_name(v)

    @field_validator("description")
    @classmethod
    def normalize_description(cls, v: str | None) -> str | None:
        return v.strip() if v is not None else None

    @field_validator("default_permissions")
    @classmethod
    def normalize_default_permissions(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return _dedupe_str_list(v)


class RoleDeleteResponse(BaseModel):
    deleted_id: str
    deleted_name: str
    reassigned_users_count: int = 0


class PermissionResponse(BaseModel):
    id: str = Field(..., title="ID")
    code: str = Field(..., title="권한 코드")
    description: str = Field(default="", title="설명")
    is_in_code: bool = Field(default=True, title="상태")
    is_system: bool = Field(default=False, title="시스템")
    role_count: int = Field(default=0, title="연결 역할")
    user_count: int = Field(default=0, title="보유 회원")
    created_at: datetime = Field(..., title="생성일")
    updated_at: datetime = Field(..., title="수정일")


class PermissionListResponse(BaseModel):
    items: list[PermissionResponse]
    total: int


class PermissionUpdateRequest(BaseModel):
    description: str = Field(default="", max_length=255)

    @field_validator("description")
    @classmethod
    def normalize_description(cls, v: str) -> str:
        return v.strip()


class PermissionSyncResponse(BaseModel):
    total: int
    added_count: int
    marked_in_code_count: int
    marked_unused_count: int


class PermissionDeleteResponse(BaseModel):
    deleted_id: str
    deleted_code: str
    affected_roles_count: int = 0
    affected_users_count: int = 0
