# import modules
from datetime import date, datetime
from pydantic import BaseModel, EmailStr, Field
from strelka.authentications import SignupRequestWithEmail


class UsersSchema(SignupRequestWithEmail):
    firstname: str = Field(min_length=1, max_length=32)
    lastname: str = Field(min_length=1, max_length=32)
    nickname: str = Field(min_length=1, max_length=32)
    birthdate: date = Field(default=date(year=1970, month=1, day=1))


class UserProfileResponse(BaseModel):
    id: str
    email: EmailStr
    firstname: str
    lastname: str
    nickname: str
    birthdate: date
    role: str = "user"
    permissions: list[str] = Field(default_factory=list)
    is_active: bool = True
    last_access_dt: datetime | None = None
    created_at: datetime


class UserProfileUpdateRequest(BaseModel):
    firstname: str | None = Field(default=None, min_length=1, max_length=32)
    lastname: str | None = Field(default=None, min_length=1, max_length=32)
    nickname: str | None = Field(default=None, min_length=1, max_length=32)
    birthdate: date | None = None


class UserWithdrawRequest(BaseModel):
    password: str = Field(min_length=1)
