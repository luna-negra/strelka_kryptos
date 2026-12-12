# import modules
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field
from strelka.authentications import SignupRequestWithEmail


class UsersSchema(SignupRequestWithEmail):
    nickname: str = Field(min_length=1, max_length=32)


class UserProfileResponse(BaseModel):
    id: str
    email: EmailStr
    nickname: str
    role: str = "user"
    permissions: list[str] = Field(default_factory=list)
    is_active: bool = True
    two_factor_enabled: bool = False
    two_factor_enabled_at: datetime | None = None
    last_access_dt: datetime | None = None
    created_at: datetime


class UserProfileUpdateRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=1, max_length=32)


class UserWithdrawRequest(BaseModel):
    password: str = Field(min_length=1)
