__all__ = [
    "account_recovery_service",
    "change_password",
    "confirm_account_recovery",
    "confirm_password_reset",
    "confirm_two_factor",
    "disable_two_factor",
    "get_authenticated_db_user",
    "get_my_profile",
    "password_reset_service",
    "request_account_recovery",
    "request_password_reset",
    "resend_verification_email",
    "setup_two_factor",
    "signup_user",
    "to_user_profile",
    "two_factor_setup_service",
    "update_my_profile",
    "verification_service",
    "verify_user_email",
    "withdraw_account",
]

# import modules
from sqlalchemy import or_, select, update
from strelka.authentications import (
    AccountRecoveryConfirmRequest,
    AccountRecoveryRequest,
    AccountRecoveryService,
    ActionStatusResponse,
    ChangePasswordRequest,
    EmailVerificationRequest,
    EmailVerificationService,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    PasswordResetService,
    ResendVerificationRequest,
    SignupResponse,
    TwoFactorConfirmRequest,
    TwoFactorDisableRequest,
    TwoFactorSetupRequest,
    TwoFactorSetupResponse,
    TwoFactorSetupService,
    VerificationActionResponse,
    hash_password,
    is_email_verification_required,
    is_two_factor_enabled,
    verify_password,
)
from strelka.exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ServiceError,
    ServiceUnavailableError,
    UnauthorizedError,
)
from strelka.loggers import Logger
from models.users import Users
from schemas.users import (
    UserProfileResponse,
    UserProfileUpdateRequest,
    UserWithdrawRequest,
    UsersSchema,
)
from . import get_storage_db
from .auth import auth_service, two_factor_challenge_service, two_factor_reset_service
from .rbac import get_role_default_permissions

AUTH_LOGGER = Logger.loggers.get("auth")

verification_service = EmailVerificationService()
password_reset_service = PasswordResetService()
account_recovery_service = AccountRecoveryService()
two_factor_setup_service = TwoFactorSetupService()


def to_user_profile(user: Users) -> UserProfileResponse:
    raw_permissions = getattr(user, "permissions", None)
    permissions = [str(p) for p in raw_permissions] if isinstance(raw_permissions, (list, tuple, set)) else []
    return UserProfileResponse(
        id=str(user.id),
        email=user.email,
        nickname=user.nickname,
        role=str(getattr(user, "role", None) or "user"),
        permissions=permissions,
        is_active=bool(getattr(user, "is_active", True)),
        two_factor_enabled=bool(getattr(user, "two_factor_enabled", False)),
        two_factor_enabled_at=getattr(user, "two_factor_enabled_at", None),
        last_access_dt=getattr(user, "last_access_dt", None),
        created_at=user.created_at,
    )


async def get_authenticated_db_user(storage_db, user_id: str) -> Users:
    rows = await storage_db.select(select(Users).where(Users.id == user_id))
    user = rows[0] if rows else None

    if user is None or getattr(user, "is_deleted", False):
        raise UnauthorizedError(
            "User account not found or withdrawn.",
            code="USER_NOT_FOUND",
        )

    if not getattr(user, "is_active", True):
        raise ForbiddenError(
            "Account is inactive or locked.",
            code="ACCOUNT_INACTIVE",
        )

    return user


async def signup_user(payload: UsersSchema) -> SignupResponse:
    storage_db = get_storage_db()

    normalized_email = payload.email.strip().lower()
    normalized_nickname = payload.nickname.strip()

    async with storage_db.transaction():
        existing = await storage_db.select(
            select(Users).where(
                or_(
                    Users.email == normalized_email,
                    Users.nickname == normalized_nickname,
                )
            )
        )
        if existing:
            raise ConflictError(
                "Email or nickname is already registered.",
                code="USER_ALREADY_EXISTS",
            )

        data = payload.model_dump()
        data["email"] = normalized_email
        data["nickname"] = normalized_nickname
        data["password"] = hash_password(payload.password)
        data["role"] = "user"
        data["permissions"] = await get_role_default_permissions("user")

        new_user = Users(**data)
        require_verification = is_email_verification_required()
        if not require_verification and hasattr(new_user, "activate"):
            new_user.activate()

        await storage_db.insert(model_instance=new_user)

    if require_verification:
        try:
            await verification_service.issue_and_send(
                email=new_user.email,
                recipient_name=new_user.nickname,
            )
        except ServiceError:
            raise
        except Exception as e:
            if AUTH_LOGGER:
                AUTH_LOGGER.error(f"failed to send verification email to '{new_user.email}': {e}")
            raise ServiceUnavailableError(
                "Account created, but failed to send verification email. Please try resending.",
                code="VERIFICATION_EMAIL_FAILED",
            )

        return SignupResponse(
            id=str(new_user.id),
            accessor=new_user.email,
            is_active=bool(new_user.is_active),
            verification_required=True,
            message="Account created. Please verify your email with the code sent to your inbox.",
        )

    return SignupResponse(
        id=str(new_user.id),
        accessor=new_user.email,
        is_active=bool(new_user.is_active),
        verification_required=False,
        message="Account created and activated.",
    )


async def verify_user_email(payload: EmailVerificationRequest) -> VerificationActionResponse:
    storage_db = get_storage_db()

    normalized_email = payload.email.strip().lower()
    rows = await storage_db.select(select(Users).where(Users.email == normalized_email))
    user = rows[0] if rows else None

    if user is None or getattr(user, "is_deleted", False):
        raise NotFoundError(
            "User not found.",
            code="USER_NOT_FOUND",
        )

    if getattr(user, "is_active", False):
        return VerificationActionResponse(
            verified=True,
            message="Account is already active.",
        )

    await verification_service.verify_code(email=normalized_email, code=payload.code)

    if hasattr(user, "activate"):
        user.activate()

    update_values: dict = {"is_active": True}
    if hasattr(user, "failed_access"):
        update_values["failed_access"] = user.failed_access

    await storage_db.update(
        update(Users)
        .where(Users.id == user.id)
        .values(**update_values)
    )
    return VerificationActionResponse(
        verified=True,
        message="Email verified. Your account is now active.",
    )


async def resend_verification_email(payload: ResendVerificationRequest) -> VerificationActionResponse:
    storage_db = get_storage_db()

    normalized_email = payload.email.strip().lower()
    rows = await storage_db.select(select(Users).where(Users.email == normalized_email))
    user = rows[0] if rows else None

    if user is not None and not getattr(user, "is_deleted", False) and not getattr(user, "is_active", False):
        await verification_service.issue_and_send(
            email=user.email,
            recipient_name=getattr(user, "nickname", None),
        )

    return VerificationActionResponse(
        verified=False,
        message="If the account exists and is pending verification, a verification code has been sent.",
    )


async def get_my_profile(user_id: str) -> UserProfileResponse:
    storage_db = get_storage_db()
    user = await get_authenticated_db_user(storage_db, user_id)
    return to_user_profile(user)


async def update_my_profile(user_id: str, payload: UserProfileUpdateRequest) -> UserProfileResponse:
    storage_db = get_storage_db()
    user = await get_authenticated_db_user(storage_db, user_id)

    raw_updates = payload.model_dump(exclude_unset=True)
    updates: dict = {}

    if "nickname" in raw_updates and raw_updates["nickname"] is not None:
        normalized_nickname = raw_updates["nickname"].strip()
        if normalized_nickname != user.nickname:
            dup_rows = await storage_db.select(
                select(Users.id).where(
                    Users.nickname == normalized_nickname,
                    Users.id != user.id,
                )
            )
            if dup_rows:
                raise ConflictError(
                    "Nickname is already in use.",
                    code="NICKNAME_CONFLICT",
                )
        updates["nickname"] = normalized_nickname

    if updates:
        await storage_db.update(
            update(Users)
            .where(Users.id == user.id)
            .values(**updates)
        )
        for key, value in updates.items():
            setattr(user, key, value)

    return to_user_profile(user)


async def _handle_wrong_password(storage_db, user: Users, error_detail: str) -> None:
    if hasattr(user, "add_failed_access"):
        user.add_failed_access()
        state_values: dict = {}
        for field in ("failed_access", "is_active"):
            if hasattr(user, field):
                state_values[field] = getattr(user, field)
        if state_values:
            await storage_db.update(
                update(Users)
                .where(Users.id == user.id)
                .values(**state_values)
            )

        if not getattr(user, "is_active", True):
            await auth_service.revoke_all_for_user(str(user.id))
            if AUTH_LOGGER:
                AUTH_LOGGER.warning(
                    f"account locked and tokens/sessions revoked after repeated wrong password for user '{user.id}'"
                )
            raise ForbiddenError(
                "Account locked due to too many failed password attempts.",
                code="ACCOUNT_LOCKED",
            )

    raise BadRequestError(
        error_detail,
        code="INVALID_PASSWORD",
    )


async def change_password(user_id: str, payload: ChangePasswordRequest) -> ActionStatusResponse:
    storage_db = get_storage_db()
    user = await get_authenticated_db_user(storage_db, user_id)

    if not verify_password(payload.current_password, user.password):
        await _handle_wrong_password(
            storage_db=storage_db,
            user=user,
            error_detail="Current password is incorrect.",
        )

    if verify_password(payload.new_password, user.password):
        raise BadRequestError(
            "New password must be different from the current password.",
            code="SAME_PASSWORD",
        )

    update_values: dict = {"password": hash_password(payload.new_password)}
    if hasattr(user, "reset_failed_access"):
        user.reset_failed_access()
        if hasattr(user, "failed_access"):
            update_values["failed_access"] = user.failed_access

    await storage_db.update(
        update(Users)
        .where(Users.id == user.id)
        .values(**update_values)
    )

    await auth_service.revoke_all_for_user(str(user.id))

    if AUTH_LOGGER:
        AUTH_LOGGER.info(f"password changed and all tokens/sessions revoked for user '{user.id}'")

    return ActionStatusResponse(
        success=True,
        message="Password changed successfully. Please sign in again.",
    )


async def request_password_reset(
    payload: PasswordResetRequest,
    *,
    base_url: str | None = None,
) -> ActionStatusResponse:
    storage_db = get_storage_db()
    normalized_email = payload.email.strip().lower()

    rows = await storage_db.select(select(Users).where(Users.email == normalized_email))
    user = rows[0] if rows else None

    is_eligible = False
    if user is not None and not getattr(user, "is_deleted", False):
        is_active = bool(getattr(user, "is_active", False))
        is_locked = getattr(user, "failed_access", 0) >= getattr(user, "max_fail", 5)
        is_eligible = is_active or is_locked

    if is_eligible:
        try:
            await password_reset_service.issue_and_send(
                user_id=str(user.id),
                email=user.email,
                base_url=base_url,
                recipient_name=getattr(user, "nickname", None),
                raise_on_cooldown=False,
            )
        except ServiceUnavailableError:
            raise
        except Exception as e:
            if AUTH_LOGGER:
                AUTH_LOGGER.error(f"failed to send password reset email to '{user.email}': {e}")

    return ActionStatusResponse(
        success=True,
        message="If the account is eligible, a password reset link and token have been sent to your email.",
    )


async def confirm_password_reset(payload: PasswordResetConfirmRequest) -> ActionStatusResponse:
    storage_db = get_storage_db()
    token_data = await password_reset_service.verify_and_consume(payload.token)

    rows = await storage_db.select(select(Users).where(Users.id == token_data["user_id"]))
    user = rows[0] if rows else None

    if user is None or getattr(user, "is_deleted", False):
        raise NotFoundError(
            "User account not found.",
            code="USER_NOT_FOUND",
        )

    is_active = bool(getattr(user, "is_active", False))
    is_locked = getattr(user, "failed_access", 0) >= getattr(user, "max_fail", 5)
    if not is_active and not is_locked:
        raise ForbiddenError(
            "Account is inactive and cannot reset password.",
            code="ACCOUNT_INACTIVE",
        )

    update_values: dict = {"password": hash_password(payload.new_password)}
    if hasattr(user, "reset_failed_access"):
        user.reset_failed_access()
        if hasattr(user, "is_active"):
            update_values["is_active"] = user.is_active
        if hasattr(user, "failed_access"):
            update_values["failed_access"] = user.failed_access

    await storage_db.update(
        update(Users)
        .where(Users.id == user.id)
        .values(**update_values)
    )

    await auth_service.revoke_all_for_user(str(user.id))

    if AUTH_LOGGER:
        AUTH_LOGGER.info(f"password reset completed and all tokens/sessions revoked for user '{user.id}'")

    return ActionStatusResponse(
        success=True,
        message="Password has been reset successfully. Please sign in with your new password.",
    )


async def withdraw_account(user_id: str, payload: UserWithdrawRequest) -> ActionStatusResponse:
    storage_db = get_storage_db()
    user = await get_authenticated_db_user(storage_db, user_id)

    if not verify_password(payload.password, user.password):
        await _handle_wrong_password(
            storage_db=storage_db,
            user=user,
            error_detail="Password is incorrect.",
        )

    update_values: dict = {}
    if hasattr(user, "delete_row"):
        user.delete_row()
        update_values["is_deleted"] = user.is_deleted
    else:
        update_values["is_deleted"] = True

    if hasattr(user, "deactivate"):
        user.deactivate()
        update_values["is_active"] = user.is_active
    else:
        update_values["is_active"] = False

    await storage_db.update(
        update(Users)
        .where(Users.id == user.id)
        .values(**update_values)
    )

    await auth_service.revoke_all_for_user(str(user.id))

    if AUTH_LOGGER:
        AUTH_LOGGER.info(f"account soft-deleted and all tokens/sessions revoked for user '{user.id}'")

    return ActionStatusResponse(
        success=True,
        message="Account has been withdrawn.",
    )


async def request_account_recovery(
    payload: AccountRecoveryRequest,
    *,
    base_url: str | None = None,
) -> ActionStatusResponse:
    import settings

    storage_db = get_storage_db()
    normalized_email = payload.email.strip().lower()
    auth_cfg = getattr(settings, "AUTH", None) or {}
    reveal_status = bool(auth_cfg.get("reveal_account_status_on_recovery", True))

    rows = await storage_db.select(select(Users).where(Users.email == normalized_email))
    user = rows[0] if rows else None

    if user is None:
        if reveal_status:
            raise NotFoundError(
                "No account found with that email address.",
                code="USER_NOT_FOUND",
            )
        return ActionStatusResponse(
            success=True,
            message="If the withdrawn account exists, an account recovery link and token have been sent to your email.",
        )

    if not getattr(user, "is_deleted", False):
        if reveal_status:
            if getattr(user, "is_active", False):
                raise BadRequestError(
                    "This account is not withdrawn. If you forgot your password, please use password reset.",
                    code="USER_NOT_DELETED_ACTIVE",
                )
            raise BadRequestError(
                "This account is inactive or suspended rather than withdrawn. Please contact an administrator.",
                code="USER_NOT_DELETED_INACTIVE",
            )
        return ActionStatusResponse(
            success=True,
            message="If the withdrawn account exists, an account recovery link and token have been sent to your email.",
        )

    try:
        await account_recovery_service.issue_and_send(
            user_id=str(user.id),
            email=user.email,
            base_url=base_url,
            recipient_name=getattr(user, "nickname", None),
            raise_on_cooldown=reveal_status,
        )
    except ServiceUnavailableError:
        raise
    except ServiceError:
        if reveal_status:
            raise
    except Exception as e:
        if AUTH_LOGGER:
            AUTH_LOGGER.error(f"failed to send account recovery email to '{user.email}': {e}")
        if reveal_status:
            raise

    return ActionStatusResponse(
        success=True,
        message="Account recovery link has been sent to your email."
        if reveal_status
        else "If the withdrawn account exists, an account recovery link and token have been sent to your email.",
    )


async def confirm_account_recovery(payload: AccountRecoveryConfirmRequest) -> ActionStatusResponse:
    storage_db = get_storage_db()
    token_data = await account_recovery_service.verify_and_consume(payload.token)

    rows = await storage_db.select(select(Users).where(Users.id == token_data["user_id"]))
    user = rows[0] if rows else None

    if user is None or user.email.strip().lower() != token_data["email"]:
        raise NotFoundError(
            "User account not found.",
            code="USER_NOT_FOUND",
        )

    if not getattr(user, "is_deleted", False):
        raise BadRequestError(
            "Account is not deleted.",
            code="USER_NOT_DELETED",
        )

    update_values: dict = {"password": hash_password(payload.new_password)}
    if hasattr(user, "recover_row"):
        user.recover_row()
        update_values["is_deleted"] = user.is_deleted
    else:
        user.is_deleted = False
        update_values["is_deleted"] = False

    if hasattr(user, "activate"):
        user.activate()
        update_values["is_active"] = user.is_active
        if hasattr(user, "failed_access"):
            update_values["failed_access"] = user.failed_access
    else:
        user.is_active = True
        update_values["is_active"] = True
        if hasattr(user, "failed_access"):
            user.failed_access = 0
            update_values["failed_access"] = 0

    await storage_db.update(
        update(Users)
        .where(Users.id == user.id)
        .values(**update_values)
    )

    await auth_service.revoke_all_for_user(str(user.id))

    if AUTH_LOGGER:
        AUTH_LOGGER.info(f"account recovered with new password and activated for user '{user.id}'")

    return ActionStatusResponse(
        success=True,
        message="Account has been recovered with a new password. Please sign in.",
    )


async def setup_two_factor(user_id: str, payload: TwoFactorSetupRequest) -> TwoFactorSetupResponse:
    if not is_two_factor_enabled():
        raise BadRequestError(
            "Two-factor authentication is disabled for this application.",
            code="TWO_FACTOR_DISABLED",
        )

    storage_db = get_storage_db()
    user = await get_authenticated_db_user(storage_db, user_id)

    if not verify_password(payload.password, user.password):
        await _handle_wrong_password(
            storage_db=storage_db,
            user=user,
            error_detail="Password is incorrect.",
        )

    if getattr(user, "two_factor_enabled", False):
        raise BadRequestError(
            "Two-factor authentication is already enabled for this account.",
            code="TWO_FACTOR_ALREADY_ENABLED",
        )

    setup_data = await two_factor_setup_service.begin_setup(
        user_id=str(user.id),
        account_name=user.email,
    )
    return TwoFactorSetupResponse(**setup_data)


async def confirm_two_factor(user_id: str, payload: TwoFactorConfirmRequest) -> UserProfileResponse:
    if not is_two_factor_enabled():
        raise BadRequestError(
            "Two-factor authentication is disabled for this application.",
            code="TWO_FACTOR_DISABLED",
        )

    storage_db = get_storage_db()
    user = await get_authenticated_db_user(storage_db, user_id)

    if getattr(user, "two_factor_enabled", False):
        raise BadRequestError(
            "Two-factor authentication is already enabled for this account.",
            code="TWO_FACTOR_ALREADY_ENABLED",
        )

    encrypted_secret = await two_factor_setup_service.confirm_setup(str(user.id), payload.code)

    if hasattr(user, "enable_two_factor"):
        user.enable_two_factor(encrypted_secret)
    else:
        user.two_factor_enabled = True
        user.two_factor_secret = encrypted_secret

    await storage_db.update(
        update(Users)
        .where(Users.id == user.id)
        .values(
            two_factor_enabled=bool(getattr(user, "two_factor_enabled", True)),
            two_factor_secret=getattr(user, "two_factor_secret", encrypted_secret),
            two_factor_enabled_at=getattr(user, "two_factor_enabled_at", None),
        )
    )

    if AUTH_LOGGER:
        AUTH_LOGGER.info(f"2FA enabled for user '{user.id}'")

    return to_user_profile(user)


async def disable_two_factor(user_id: str, payload: TwoFactorDisableRequest) -> ActionStatusResponse:
    storage_db = get_storage_db()
    user = await get_authenticated_db_user(storage_db, user_id)

    if not verify_password(payload.password, user.password):
        await _handle_wrong_password(
            storage_db=storage_db,
            user=user,
            error_detail="Password is incorrect.",
        )

    await two_factor_challenge_service.verify_user_totp(user, payload.code)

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
        AUTH_LOGGER.info(f"2FA disabled and tokens/sessions revoked for user '{user.id}'")

    return ActionStatusResponse(
        success=True,
        message="Two-factor authentication has been disabled. Please sign in again.",
    )
