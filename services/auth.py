__all__ = [
    "auth_service",
    "find_user_by_email_with_auth_updater",
    "revoke_session_id",
    "revoke_token_value",
    "signin_for_session",
    "signin_with_token",
    "signout_all_devices",
    "signout_credentials",
]

# import modules
from sqlalchemy import select, update
from strelka.authentications import (
    AuthService,
    AuthUserResponse,
    TokenResponse,
)
from models.users import Users
from . import get_storage_db

auth_service = AuthService()


async def find_user_by_email_with_auth_updater(email: str):
    storage_db = get_storage_db()
    normalized_email = email.strip().lower()
    rows = await storage_db.select(select(Users).where(Users.email == normalized_email))
    user = rows[0] if rows else None

    async def _persist_auth_state(updated_user: Users) -> None:
        state_values = {}
        for field in ("failed_access", "is_active", "last_access_dt"):
            if hasattr(updated_user, field):
                state_values[field] = getattr(updated_user, field)

        if state_values:
            await storage_db.update(
                update(Users)
                .where(Users.id == updated_user.id)
                .values(**state_values)
            )

    return user, _persist_auth_state


async def signin_with_token(email: str, password: str) -> TokenResponse:
    user, on_user_updated = await find_user_by_email_with_auth_updater(email)
    return await auth_service.signin_with_token(
        user=user,
        plain_password=password,
        on_user_updated=on_user_updated,
    )


async def signin_for_session(email: str, password: str) -> tuple[AuthUserResponse, str]:
    user, on_user_updated = await find_user_by_email_with_auth_updater(email)
    return await auth_service.signin_for_session(
        user=user,
        plain_password=password,
        on_user_updated=on_user_updated,
    )


async def revoke_token_value(token: str | None) -> bool:
    return await auth_service.revoke_token_value(token)


async def revoke_session_id(session_id: str | None) -> bool:
    return await auth_service.revoke_session_id(session_id)


async def signout_credentials(*, token: str | None = None, session_id: str | None = None) -> bool:
    token_revoked = await revoke_token_value(token)
    session_revoked = await revoke_session_id(session_id)
    return token_revoked or session_revoked


async def signout_all_devices(user_id: str) -> int:
    return await auth_service.revoke_all_for_user(user_id)
