# import modules
from urllib.parse import quote
from fastapi import Request
from pydantic import ValidationError
from strelka.authentications import (
    TwoFactorChallengeResponse,
    TwoFactorResetRequest,
    TwoFactorVerifyRequest,
    is_email_verification_required,
    is_two_factor_enabled,
)
from strelka.exceptions import ServiceError, ServiceUnavailableError
from strelka.loggers import Logger
from strelka.views import extract_error_message
from schemas.auth import SigninRequestWithEmail
from services.auth import (
    request_two_factor_reset,
    signin_for_session,
    verify_two_factor_for_session,
)
from . import (
    complete_nicegui_signin,
    loading_scope,
    notify_error,
    notify_info,
    sanitize_next_url,
    service_layout,
    service_page,
    t,
    ui,
)

AUTH_LOGGER = Logger.loggers.get("auth")


@service_page("/signin", guest_only=True)
def signin_page(request: Request, next: str = "/"):
    safe_next = sanitize_next_url(next, default="/")
    verify_enabled = is_email_verification_required()
    two_factor_app_enabled = is_two_factor_enabled()

    with service_layout(title=t("common.brand", request=request), request=request, show_footer=False) as layout:
        layout.container.classes("items-center justify-center min-h-[75vh]")

        with ui.card().classes("w-full max-w-md p-8 shadow-sm border border-slate-200 bg-white") as card:
            challenge_state = {"token": "", "email": ""}

            def render_signin_form() -> None:
                card.clear()
                with card:
                    ui.label(t("auth.signin_title", request=request)).classes("text-2xl font-bold text-slate-900 mb-1")
                    ui.label(t("auth.signin_subtitle", request=request)).classes("text-sm text-slate-500 mb-6")

                    email_input = ui.input(
                        t("fields.email", request=request),
                        value=challenge_state["email"],
                    ).props("type=email outlined").classes("w-full mb-3")
                    password_input = ui.input(
                        t("fields.password", request=request),
                        password=True,
                        password_toggle_button=True,
                    ).props("outlined").classes("w-full mb-2")

                    error_label = ui.label("").classes("text-sm text-red-600 mb-3")
                    error_label.visible = False

                    def _build_verify_url() -> str:
                        entered_email = (email_input.value or "").strip()
                        if entered_email:
                            return f"/signup?mode=verify&email={quote(entered_email)}"
                        return "/signup?mode=verify"

                    verify_action_row = ui.row().classes("w-full items-center justify-end -mt-1 mb-3")
                    verify_action_row.visible = False
                    with verify_action_row:
                        ui.button(
                            t("auth.verify_email_arrow", request=request),
                            on_click=lambda: ui.navigate.to(_build_verify_url()),
                        ).props("flat dense no-caps color=primary").classes("text-xs font-medium")

                    async def handle_signin():
                        error_label.visible = False
                        verify_action_row.visible = False
                        entered_email = (email_input.value or "").strip()
                        challenge_state["email"] = entered_email
                        try:
                            payload = SigninRequestWithEmail(
                                email=entered_email,
                                password=password_input.value or "",
                            )
                            with loading_scope(signin_btn):
                                result = await signin_for_session(payload.email, payload.password)
                            if isinstance(result, TwoFactorChallengeResponse):
                                challenge_state["token"] = result.challenge_token
                                render_totp_form()
                                return
                            _, session_id = result
                            await complete_nicegui_signin(session_id, next_url=safe_next)
                        except (ValidationError, ServiceError) as exc:
                            msg = extract_error_message(
                                exc,
                                fallback=t("auth.signin_fallback_error", request=request),
                                request=request,
                            )
                            error_label.text = msg
                            error_label.visible = True
                            if (
                                verify_enabled
                                and isinstance(exc, ServiceError)
                                and getattr(exc, "code", None) == "ACCOUNT_INACTIVE"
                            ):
                                verify_action_row.visible = True
                            if isinstance(exc, ServiceUnavailableError):
                                notify_error(msg, request=request)
                        except Exception as exc:
                            if AUTH_LOGGER:
                                AUTH_LOGGER.error(f"unexpected error during NiceGUI signin: {exc}")
                            msg = extract_error_message(
                                exc,
                                fallback=t("common.error_generic", request=request),
                                request=request,
                            )
                            error_label.text = msg
                            error_label.visible = True
                            notify_error(msg, request=request)

                    email_input.on("keydown.enter", handle_signin)
                    password_input.on("keydown.enter", handle_signin)
                    signin_btn = ui.button(t("auth.signin_submit", request=request), on_click=handle_signin).props(
                        "color=primary no-caps"
                    ).classes("w-full py-2 mb-4")

                    with ui.row().classes("w-full justify-between text-xs text-slate-500 flex-wrap gap-2"):
                        ui.link(t("nav.signup", request=request), "/signup").classes("text-blue-600 no-underline")
                        with ui.row().classes("gap-3 flex-wrap"):
                            ui.link(t("auth.find_password", request=request), "/reset-password").classes(
                                "text-slate-500 hover:text-slate-800 no-underline"
                            )
                            ui.link(t("auth.recover_account", request=request), "/recover-account").classes(
                                "text-slate-500 hover:text-slate-800 no-underline"
                            )
                            if two_factor_app_enabled:
                                ui.link(t("auth.disable_2fa_link", request=request), "/disable-2fa").classes(
                                    "text-slate-500 hover:text-slate-800 no-underline"
                                )

            def render_totp_form() -> None:
                card.clear()
                with card:
                    ui.label(t("auth.two_factor_title", request=request)).classes(
                        "text-2xl font-bold text-slate-900 mb-1"
                    )
                    ui.label(t("auth.two_factor_subtitle", request=request)).classes("text-sm text-slate-500 mb-5")

                    code_input = ui.input(
                        t("auth.two_factor_code_label", request=request),
                        placeholder="123456",
                    ).props("outlined maxlength=12 inputmode=numeric autocomplete=one-time-code").classes(
                        "w-full mb-3"
                    )

                    error_label = ui.label("").classes("text-sm text-red-600 mb-3")
                    error_label.visible = False

                    async def handle_verify_totp():
                        error_label.visible = False
                        try:
                            payload = TwoFactorVerifyRequest(
                                challenge_token=challenge_state["token"],
                                code=(code_input.value or "").strip(),
                            )
                            with loading_scope(verify_btn):
                                _, session_id = await verify_two_factor_for_session(payload)
                            await complete_nicegui_signin(session_id, next_url=safe_next)
                        except (ValidationError, ServiceError) as exc:
                            msg = extract_error_message(
                                exc,
                                fallback=t("auth.two_factor_verify_fallback_error", request=request),
                                request=request,
                            )
                            error_label.text = msg
                            error_label.visible = True
                            if isinstance(exc, ServiceUnavailableError):
                                notify_error(msg, request=request)
                        except Exception as exc:
                            if AUTH_LOGGER:
                                AUTH_LOGGER.error(f"unexpected error during NiceGUI 2FA verify: {exc}")
                            msg = extract_error_message(
                                exc,
                                fallback=t("common.error_generic", request=request),
                                request=request,
                            )
                            error_label.text = msg
                            error_label.visible = True
                            notify_error(msg, request=request)

                    async def handle_request_reset():
                        error_label.visible = False
                        try:
                            payload = TwoFactorResetRequest(challenge_token=challenge_state["token"])
                            with loading_scope(reset_btn):
                                await request_two_factor_reset(payload, base_url=str(request.base_url))
                        except (ValidationError, ServiceError) as exc:
                            msg = extract_error_message(exc, request=request)
                            error_label.text = msg
                            error_label.visible = True
                            if isinstance(exc, ServiceUnavailableError):
                                notify_error(msg, request=request)
                            return
                        except Exception as exc:
                            if AUTH_LOGGER:
                                AUTH_LOGGER.error(f"unexpected error requesting 2FA reset from signin: {exc}")
                            msg = extract_error_message(
                                exc,
                                fallback=t("common.error_generic", request=request),
                                request=request,
                            )
                            error_label.text = msg
                            error_label.visible = True
                            notify_error(msg, request=request)
                            return

                        notify_info(t("auth.two_factor_reset_sent", request=request))

                    code_input.on("keydown.enter", handle_verify_totp)
                    verify_btn = ui.button(
                        t("auth.two_factor_verify_btn", request=request),
                        on_click=handle_verify_totp,
                    ).props("color=primary no-caps").classes("w-full py-2 mb-3")

                    with ui.row().classes("w-full justify-between items-center text-xs text-slate-500 mt-1"):
                        ui.button(
                            t("auth.back_to_signin", request=request),
                            on_click=render_signin_form,
                        ).props("flat dense no-caps color=grey-7")
                        reset_btn = ui.button(
                            t("auth.two_factor_lost_device_btn", request=request),
                            on_click=handle_request_reset,
                        ).props("flat dense no-caps color=primary")

            render_signin_form()
