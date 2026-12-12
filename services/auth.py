__all__ = [
    "auth_service",
    "confirm_two_factor_reset",
    "find_user_by_email_with_auth_updater",
    "find_user_by_id",
    "request_two_factor_reset",
    "revoke_session_id",
    "revoke_token_value",
    "signin_for_session",
    "signin_with_token",
    "signout_all_devices",
    "signout_credentials",
    "two_factor_challenge_service",
    "two_factor_reset_service",
    "verify_two_factor_for_session",
    "verify_two_factor_for_token",
]

# import modules
from sqlalchemy import select, update
from strelka.authentications import (
    ActionStatusResponse,
    AuthService,
    AuthUserResponse,
    TokenResponse,
    TwoFactorChallengeResponse,
    TwoFactorChallengeService,
    TwoFactorResetConfirmRequest,
    TwoFactorResetRequest,
    TwoFactorResetService,
    TwoFactorVerifyRequest,
    is_two_factor_enabled,
    should_require_two_factor,
)
from strelka.exceptions import (
    BadRequestError,
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
)
from strelka.loggers import Logger
from models.users import Users
from . import get_storage_db

AUTH_LOGGER = Logger.loggers.get("auth")

auth_service = AuthService()
two_factor_challenge_service = TwoFactorChallengeService()
two_factor_reset_service = TwoFactorResetService()


async def find_user_by_id(user_id: str) -> Users | None:
    storage_db = get_storage_db()
    rows = await storage_db.select(select(Users).where(Users.id == str(user_id).strip()))
    return rows[0] if rows else None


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


async def signin_with_token(email: str, password: str) -> TokenResponse | TwoFactorChallengeResponse:
    user, on_user_updated = await find_user_by_email_with_auth_updater(email)
    verified_user = await auth_service.authenticate_user(
        user=user,
        plain_password=password,
        on_user_updated=on_user_updated,
    )
    if should_require_two_factor(verified_user):
        return await two_factor_challenge_service.issue(
            str(verified_user.id),
            mode="token",
            email=getattr(verified_user, "email", None),
        )
    return await auth_service.complete_token_signin(verified_user)


async def signin_for_session(
    email: str,
    password: str,
) -> tuple[AuthUserResponse, str] | TwoFactorChallengeResponse:
    user, on_user_updated = await find_user_by_email_with_auth_updater(email)
    verified_user = await auth_service.authenticate_user(
        user=user,
        plain_password=password,
        on_user_updated=on_user_updated,
    )
    if should_require_two_factor(verified_user):
        return await two_factor_challenge_service.issue(
            str(verified_user.id),
            mode="session",
            email=getattr(verified_user, "email", None),
        )
    return await auth_service.complete_session_signin(verified_user)


async def verify_two_factor_for_token(payload: TwoFactorVerifyRequest) -> TokenResponse:
    if not is_two_factor_enabled():
        raise BadRequestError(
            "Two-factor authentication is disabled for this application.",
            code="TWO_FACTOR_DISABLED",
        )
    user, _ = await two_factor_challenge_service.verify_challenge(
        payload.challenge_token,
        find_user_by_id,
        payload.code,
    )
    return await auth_service.complete_token_signin(user)


async def verify_two_factor_for_session(payload: TwoFactorVerifyRequest) -> tuple[AuthUserResponse, str]:
    if not is_two_factor_enabled():
        raise BadRequestError(
            "Two-factor authentication is disabled for this application.",
            code="TWO_FACTOR_DISABLED",
        )
    user, _ = await two_factor_challenge_service.verify_challenge(
        payload.challenge_token,
        find_user_by_id,
        payload.code,
    )
    return await auth_service.complete_session_signin(user)


async def request_two_factor_reset(
    payload: TwoFactorResetRequest,
    *,
    base_url: str | None = None,
) -> ActionStatusResponse:
    if not is_two_factor_enabled():
        raise BadRequestError(
            "Two-factor authentication is disabled for this application.",
            code="TWO_FACTOR_DISABLED",
        )

    user: Users | None = None
    if payload.challenge_token and str(payload.challenge_token).strip():
        challenge_payload = await two_factor_challenge_service.peek(payload.challenge_token)
        user = await find_user_by_id(str(challenge_payload.get("user_id", "")))
        if user is None or getattr(user, "is_deleted", False):
            raise NotFoundError(
                "User account not found.",
                code="USER_NOT_FOUND",
            )
        if not getattr(user, "is_active", True):
            raise ForbiddenError(
                "Account is inactive or locked.",
                code="ACCOUNT_INACTIVE",
            )
    else:
        raw_user, on_user_updated = await find_user_by_email_with_auth_updater(str(payload.email or ""))
        user = await auth_service.authenticate_user(
            user=raw_user,
            plain_password=str(payload.password or ""),
            on_user_updated=on_user_updated,
        )

    if not getattr(user, "two_factor_enabled", False):
        raise BadRequestError(
            "Two-factor authentication is not enabled for this account.",
            code="TWO_FACTOR_NOT_ENABLED",
        )

    try:
        await two_factor_reset_service.issue_and_send(
            user_id=str(user.id),
            email=user.email,
            base_url=base_url,
            recipient_name=getattr(user, "nickname", None),
            raise_on_cooldown=True,
        )
    except ServiceUnavailableError:
        raise
    except Exception as exc:
        if hasattr(exc, "status_code"):
            raise
        if AUTH_LOGGER:
            AUTH_LOGGER.error(f"failed to send 2FA reset email to '{user.email}': {exc}")
        raise ServiceUnavailableError(
            "Failed to send two-factor disable email. Please try again later.",
            code="MAIL_SEND_FAILED",
        ) from exc

    return ActionStatusResponse(
        success=True,
        message="A confirmation email to disable two-factor authentication has been sent.",
    )


async def confirm_two_factor_reset(payload: TwoFactorResetConfirmRequest) -> ActionStatusResponse:
    storage_db = get_storage_db()
    token_data = await two_factor_reset_service.verify_and_consume(payload.token)

    rows = await storage_db.select(select(Users).where(Users.id == token_data["user_id"]))
    user = rows[0] if rows else None

    if (
        user is None
        or getattr(user, "is_deleted", False)
        or user.email.strip().lower() != token_data["email"]
    ):
        raise NotFoundError(
            "User account not found.",
            code="USER_NOT_FOUND",
        )

    if hasattr(user, "disable_two_factor"):
        user.disable_two_factor()
    else:
        user.two_factor_enabled = False
        user.two_factor_secret = None
        user.two_factor_enabled_at = None

    await storage_db.update(
        update(Users)
        .where(Users.id == user.id)
        .values(
            two_factor_enabled=False,
            two_factor_secret=None,
            two_factor_enabled_at=None,
        )
    )

    await auth_service.revoke_all_for_user(str(user.id))

    try:
        await two_factor_reset_service.send_disabled_notice(
            email=user.email,
            recipient_name=getattr(user, "nickname", None),
            reason="self_service",
        )
    except Exception as exc:
        if AUTH_LOGGER:
            AUTH_LOGGER.warning(f"failed to send 2FA disabled notice to '{user.email}': {exc}")

    if AUTH_LOGGER:
        AUTH_LOGGER.info(f"self-service 2FA reset completed and tokens/sessions revoked for user '{user.id}'")

    return ActionStatusResponse(
        success=True,
        message="Two-factor authentication has been disabled. Please sign in with your password.",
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
