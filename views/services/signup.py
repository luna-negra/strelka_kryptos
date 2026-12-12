# import modules
from fastapi import Request
from pydantic import ValidationError
from strelka.authentications import (
    EmailVerificationRequest,
    ResendVerificationRequest,
)
from strelka.exceptions import ServiceError, ServiceUnavailableError
from strelka.loggers import Logger
from strelka.views import extract_error_message
from schemas.users import UsersSchema
from services.users import (
    resend_verification_email,
    signup_user,
    verify_user_email,
)
from . import (
    loading_scope,
    notify_error,
    notify_info,
    notify_success,
    service_layout,
    service_page,
    t,
    ui,
)

AUTH_LOGGER = Logger.loggers.get("auth")


@service_page("/signup", guest_only=True)
def signup_page(request: Request, mode: str = "", email: str = ""):
    verify_mode = mode.strip().lower() == "verify"

    with service_layout(title=t("common.brand", request=request), request=request, show_footer=False) as layout:
        layout.container.classes("items-center justify-center min-h-[75vh]")

        with ui.card().classes("w-full max-w-md p-8 shadow-sm border border-slate-200 bg-white") as card:
            state = {"email": email.strip()}

            def render_signup_form() -> None:
                card.clear()
                with card:
                    ui.label(t("auth.signup_title", request=request)).classes("text-2xl font-bold text-slate-900 mb-1")
                    ui.label(t("auth.signup_subtitle", request=request)).classes("text-sm text-slate-500 mb-5")

                    email_input = ui.input(t("fields.email", request=request)).props(
                        "type=email outlined"
                    ).classes("w-full mb-3")
                    password_input = ui.input(
                        t("fields.password", request=request),
                        password=True,
                        password_toggle_button=True,
                        on_change=lambda _e: _sync_pw_match(),
                    ).props("outlined").classes("w-full mb-3")
                    password_confirm_input = ui.input(
                        t("auth.password_confirm", request=request),
                        password=True,
                        password_toggle_button=True,
                        on_change=lambda _e: _sync_pw_match(),
                    ).props("outlined").classes("w-full mb-1")

                    match_label = ui.label("").classes("text-xs mb-3")
                    match_label.visible = False

                    def _sync_pw_match(_e=None) -> None:
                        pw_val = password_input.value or ""
                        confirm_val = password_confirm_input.value or ""
                        if not confirm_val:
                            match_label.visible = False
                            return
                        match_label.visible = True
                        if pw_val == confirm_val:
                            match_label.text = t("auth.password_match_ok", request=request)
                            match_label.classes(replace="text-xs text-emerald-600 mb-3")
                        else:
                            match_label.text = t("auth.password_mismatch_live", request=request)
                            match_label.classes(replace="text-xs text-red-600 mb-3")

                    nickname_input = ui.input(t("fields.nickname", request=request)).props("outlined").classes(
                        "w-full mb-3"
                    )

                    error_label = ui.label("").classes("text-sm text-red-600 mb-3")
                    error_label.visible = False

                    async def handle_signup():
                        error_label.visible = False
                        pw_val = password_input.value or ""
                        pw_confirm_val = password_confirm_input.value or ""
                        if pw_val != pw_confirm_val:
                            error_label.text = t("auth.password_mismatch", request=request)
                            error_label.visible = True
                            return

                        try:
                            payload = UsersSchema(
                                email=(email_input.value or "").strip(),
                                password=pw_val,
                                nickname=(nickname_input.value or "").strip(),
                            )
                            with loading_scope(signup_btn):
                                result = await signup_user(payload)
                        except (ValidationError, ServiceError) as exc:
                            msg = extract_error_message(
                                exc,
                                fallback=t("auth.signup_fallback_error", request=request),
                                request=request,
                            )
                            error_label.text = msg
                            error_label.visible = True
                            if isinstance(exc, ServiceUnavailableError):
                                notify_error(msg, request=request)
                            return
                        except Exception as exc:
                            if AUTH_LOGGER:
                                AUTH_LOGGER.error(f"unexpected error during NiceGUI signup: {exc}")
                            msg = extract_error_message(
                                exc,
                                fallback=t("common.error_generic", request=request),
                                request=request,
                            )
                            error_label.text = msg
                            error_label.visible = True
                            notify_error(msg, request=request)
                            return

                        state["email"] = result.accessor
                        if result.verification_required:
                            notify_info(t("auth.signup_verify_required", request=request))
                            render_verify_form()
                        else:
                            notify_success(t("auth.signup_success", request=request))
                            ui.navigate.to("/signin")

                    for inp in (
                        email_input,
                        password_input,
                        password_confirm_input,
                        nickname_input,
                    ):
                        inp.on("keydown.enter", handle_signup)

                    signup_btn = ui.button(t("auth.signup_submit", request=request), on_click=handle_signup).props(
                        "color=primary no-caps"
                    ).classes("w-full py-2 mb-3")
                    with ui.row().classes("w-full justify-between text-xs text-slate-500"):
                        ui.link(t("auth.already_have_account", request=request), "/signin").classes(
                            "text-blue-600 no-underline"
                        )
                        ui.button(t("auth.enter_code", request=request), on_click=render_verify_form).props(
                            "flat dense no-caps color=grey-7"
                        ).classes("text-xs")

            def render_verify_form() -> None:
                card.clear()
                with card:
                    ui.label(t("auth.verify_title", request=request)).classes("text-2xl font-bold text-slate-900 mb-1")
                    ui.label(t("auth.verify_subtitle", request=request)).classes("text-sm text-slate-500 mb-5")

                    email_input = ui.input(
                        t("fields.email", request=request),
                        value=state["email"],
                    ).props("type=email outlined").classes("w-full mb-3")
                    code_input = ui.input(t("auth.verify_code", request=request)).props("outlined").classes(
                        "w-full mb-3"
                    )

                    error_label = ui.label("").classes("text-sm text-red-600 mb-3")
                    error_label.visible = False

                    async def handle_verify():
                        error_label.visible = False
                        try:
                            payload = EmailVerificationRequest(
                                email=(email_input.value or "").strip(),
                                code=(code_input.value or "").strip(),
                            )
                            await verify_user_email(payload)
                        except (ValidationError, ServiceError) as exc:
                            msg = extract_error_message(
                                exc,
                                fallback=t("auth.verify_fallback_error", request=request),
                                request=request,
                            )
                            error_label.text = msg
                            error_label.visible = True
                            if isinstance(exc, ServiceUnavailableError):
                                notify_error(msg, request=request)
                            return
                        except Exception as exc:
                            if AUTH_LOGGER:
                                AUTH_LOGGER.error(f"unexpected error during email verification: {exc}")
                            msg = extract_error_message(
                                exc,
                                fallback=t("common.error_generic", request=request),
                                request=request,
                            )
                            error_label.text = msg
                            error_label.visible = True
                            notify_error(msg, request=request)
                            return

                        notify_success(t("auth.verify_success", request=request))
                        ui.navigate.to("/signin")

                    async def handle_resend():
                        error_label.visible = False
                        try:
                            payload = ResendVerificationRequest(email=(email_input.value or "").strip())
                            await resend_verification_email(payload)
                        except (ValidationError, ServiceError) as exc:
                            msg = extract_error_message(exc, request=request)
                            error_label.text = msg
                            error_label.visible = True
                            if isinstance(exc, ServiceUnavailableError):
                                notify_error(msg, request=request)
                            return
                        except Exception as exc:
                            if AUTH_LOGGER:
                                AUTH_LOGGER.error(f"unexpected error during verification resend: {exc}")
                            msg = extract_error_message(
                                exc,
                                fallback=t("common.error_generic", request=request),
                                request=request,
                            )
                            error_label.text = msg
                            error_label.visible = True
                            notify_error(msg, request=request)
                            return

                        notify_info(t("auth.verify_resent", request=request))

                    email_input.on("keydown.enter", handle_verify)
                    code_input.on("keydown.enter", handle_verify)

                    ui.button(t("auth.verify_submit", request=request), on_click=handle_verify).props(
                        "color=primary no-caps"
                    ).classes("w-full py-2 mb-2")
                    with ui.row().classes("w-full justify-between items-center mt-2"):
                        ui.button(t("auth.verify_resend", request=request), on_click=handle_resend).props(
                            "flat dense no-caps color=primary"
                        )
                        if verify_mode:
                            ui.link(t("auth.back_to_signin", request=request), "/signin").classes(
                                "text-xs text-slate-500 hover:text-slate-800 no-underline"
                            )
                        else:
                            ui.button(t("auth.back_to_signup", request=request), on_click=render_signup_form).props(
                                "flat dense no-caps color=grey-7"
                            )

            if verify_mode:
                render_verify_form()
            else:
                render_signup_form()
