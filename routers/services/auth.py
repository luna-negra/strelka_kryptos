# import modules
from fastapi import Depends, Request
from strelka.authentications import (
    AuthUserResponse,
    get_current_user,
    require_authenticated,
)
from strelka.middlewares.authentication import StrelkaAuthUsers
from schemas.auth import (
    ActionStatusResponse,
    SessionSigninResponse,
    SigninRequestWithEmail,
    TokenResponse,
    TwoFactorChallengeResponse,
    TwoFactorResetConfirmRequest,
    TwoFactorResetRequest,
    TwoFactorVerifyRequest,
)
from services.auth import (
    auth_service,
    confirm_two_factor_reset,
    request_two_factor_reset,
    signin_for_session,
    signin_with_token,
    signout_all_devices,
    signout_credentials,
    verify_two_factor_for_session,
    verify_two_factor_for_token,
)
from . import APIRouter

router = APIRouter(tags=["auth"])


@router.post("/signin", response_model=TokenResponse | TwoFactorChallengeResponse)
async def signin(payload: SigninRequestWithEmail):
    return await signin_with_token(payload.email, payload.password)


@router.post("/2fa/verify", response_model=TokenResponse)
async def verify_2fa_token(payload: TwoFactorVerifyRequest):
    return await verify_two_factor_for_token(payload)


@router.post("/session/signin", response_model=SessionSigninResponse | TwoFactorChallengeResponse)
async def session_signin(request: Request, payload: SigninRequestWithEmail):
    if "session" not in request.scope:
        raise RuntimeError("SessionMiddleware must be installed before calling session_signin.")

    result = await signin_for_session(payload.email, payload.password)
    if isinstance(result, TwoFactorChallengeResponse):
        return result

    user_info, session_id = result
    request.session[auth_service.session_id_key] = session_id
    return SessionSigninResponse(authenticated=True, user=user_info)


@router.post("/session/2fa/verify", response_model=SessionSigninResponse)
async def verify_2fa_session(request: Request, payload: TwoFactorVerifyRequest):
    if "session" not in request.scope:
        raise RuntimeError("SessionMiddleware must be installed before calling verify_2fa_session.")

    user_info, session_id = await verify_two_factor_for_session(payload)
    request.session[auth_service.session_id_key] = session_id
    return SessionSigninResponse(authenticated=True, user=user_info)


@router.post("/2fa/reset/request", response_model=ActionStatusResponse)
async def request_2fa_reset(request: Request, payload: TwoFactorResetRequest):
    return await request_two_factor_reset(payload, base_url=str(request.base_url))


@router.post("/2fa/reset/confirm", response_model=ActionStatusResponse)
async def confirm_2fa_reset(payload: TwoFactorResetConfirmRequest):
    return await confirm_two_factor_reset(payload)


@router.post("/signout")
async def signout(
    request: Request,
    _user: StrelkaAuthUsers | None = Depends(get_current_user),
):
    token = auth_service._extract_bearer_token(request)
    session_id = request.session.pop(auth_service.session_id_key, None) if "session" in request.scope else None
    revoked = await signout_credentials(token=token, session_id=session_id)
    return {"signed_out": True, "revoked": revoked}


@router.post("/signout-all")
async def signout_all(
    request: Request,
    user: StrelkaAuthUsers = Depends(require_authenticated),
):
    if "session" in request.scope:
        request.session.pop(auth_service.session_id_key, None)

    revoked_count = await signout_all_devices(user.id)
    return {"signed_out_all": True, "revoked_count": revoked_count}


@router.get("/me", response_model=AuthUserResponse)
async def me(user: StrelkaAuthUsers = Depends(require_authenticated)):
    return AuthUserResponse(
        id=user.id,
        accessor=user.accessor,
        role=user.role,
        permissions=user.permissions,
    )
