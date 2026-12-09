# import modules
from urllib.parse import quote
from fastapi import Request
from pydantic import ValidationError
from strelka.authentications import (
    AccountRecoveryConfirmRequest,
    AccountRecoveryRequest,
)
from strelka.exceptions import ServiceError, ServiceUnavailableError
from strelka.loggers import Logger
from strelka.views import extract_error_message
from services.users import (
    confirm_account_recovery,
    request_account_recovery,
)
from . import (
    notify_error,
    notify_info,
    notify_success,
    service_layout,
    service_page,
    t,
    ui,
)

AUTH_LOGGER = Logger.loggers.get("auth")


def _localize_recovery_error(exc: ServiceError | ValidationError | Exception, request: Request) -> str:
    if isinstance(exc, ServiceError):
        code_map = {
            "USER_NOT_FOUND": "auth.recover_err_not_found",
            "USER_NOT_DELETED_ACTIVE": "auth.recover_err_not_deleted_active",
            "USER_NOT_DELETED_INACTIVE": "auth.recover_err_not_deleted_inactive",
        }
        key = code_map.get(getattr(exc, "code", "") or "")
        if key:
            return t(key, request=request, default=exc.message)
    return extract_error_message(exc, request=request)


@service_page("/recover-account")
def recover_account_page(request: Request, token: str = ""):
    resolved_token = token.strip()

    with service_layout(title=t("common.brand", request=request), request=request, show_footer=False) as layout:
        layout.container.classes("items-center justify-center min-h-[75vh]")

        with ui.card().classes("w-full max-w-md p-8 shadow-sm border border-slate-200 bg-white") as card:
            def render_request_form() -> None:
                card.clear()
                req_state = {"last_email": ""}
                with card:
                    ui.label(t("auth.recover_title", request=request)).classes(
                        "text-2xl font-bold text-slate-900 mb-1"
                    )
                    ui.label(t("auth.recover_subtitle", request=request)).classes("text-sm text-slate-500 mb-5")

                    email_input = ui.input(t("fields.email", request=request)).props(
                        "type=email outlined"
                    ).classes("w-full mb-3")
                    error_label = ui.label("").classes("text-sm text-red-600 mb-3")
                    error_label.visible = False

                    def _go_reset_password() -> None:
                        target_email = (req_state["last_email"] or email_input.value or "").strip()
                        if target_email:
                            ui.navigate.to(f"/reset-password?email={quote(target_email)}")
                        else:
                            ui.navigate.to("/reset-password")

                    async def handle_request():
                        error_label.visible = False
                        reset_pw_btn.visible = False
                        entered_email = (email_input.value or "").strip()
                        req_state["last_email"] = entered_email
                        try:
                            payload = AccountRecoveryRequest(email=entered_email)
                            await request_account_recovery(payload, base_url=str(request.base_url))
                        except (ValidationError, ServiceError) as exc:
                            msg = _localize_recovery_error(exc, request)
                            error_label.text = msg
                            error_label.visible = True
                            if isinstance(exc, ServiceUnavailableError):
                                notify_error(msg, request=request)
                            if isinstance(exc, ServiceError) and getattr(exc, "code", None) == "USER_NOT_DELETED_ACTIVE":
                                reset_pw_btn.visible = True
                            return
                        except Exception as exc:
                            if AUTH_LOGGER:
                                AUTH_LOGGER.error(f"unexpected error during account recovery request: {exc}")
                            msg = extract_error_message(
                                exc,
                                fallback=t("common.error_generic", request=request),
                                request=request,
                            )
                            error_label.text = msg
                            error_label.visible = True
                            notify_error(msg, request=request)
                            return

                        notify_info(t("auth.recover_requested", request=request))

                    email_input.on("keydown.enter", handle_request)

                    ui.button(t("auth.recover_request_btn", request=request), on_click=handle_request).props(
                        "color=primary no-caps"
                    ).classes("w-full py-2 mb-3")
                    with ui.row().classes("w-full justify-between items-center text-xs text-slate-500"):
                        ui.link(t("auth.back_to_signin", request=request), "/signin").classes(
                            "text-slate-500 hover:text-slate-800 no-underline"
                        )
                        reset_pw_btn = ui.button(
                            t("auth.find_password_arrow", request=request),
                            on_click=_go_reset_password,
                        ).props("flat dense no-caps color=primary").classes("text-xs font-medium")
                        reset_pw_btn.visible = False

            def render_confirm_form(url_token: str) -> None:
                card.clear()
                with card:
                    ui.label(t("auth.recover_confirm_title", request=request)).classes(
                        "text-2xl font-bold text-slate-900 mb-1"
                    )
                    ui.label(t("auth.recover_confirm_subtitle", request=request)).classes(
                        "text-sm text-slate-500 mb-5"
                    )

                    new_password_input = ui.input(
                        t("auth.new_password", request=request),
                        password=True,
                        password_toggle_button=True,
                        on_change=lambda _e: _sync_pw_match(),
                    ).props("outlined").classes("w-full mb-3")
                    new_password_confirm_input = ui.input(
                        t("auth.new_password_confirm", request=request),
                        password=True,
                        password_toggle_button=True,
                        on_change=lambda _e: _sync_pw_match(),
                    ).props("outlined").classes("w-full mb-1")

                    match_label = ui.label("").classes("text-xs mb-3")
                    match_label.visible = False

                    def _sync_pw_match(_e=None) -> None:
                        pw_val = new_password_input.value or ""
                        confirm_val = new_password_confirm_input.value or ""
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

                    error_label = ui.label("").classes("text-sm text-red-600 mb-3")
                    error_label.visible = False

                    async def handle_confirm():
                        error_label.visible = False
                        pw_val = new_password_input.value or ""
                        pw_confirm_val = new_password_confirm_input.value or ""
                        if pw_val != pw_confirm_val:
                            error_label.text = t("auth.password_mismatch", request=request)
                            error_label.visible = True
                            return

                        try:
                            payload = AccountRecoveryConfirmRequest(
                                token=url_token,
                                new_password=pw_val,
                            )
                            await confirm_account_recovery(payload)
                        except (ValidationError, ServiceError) as exc:
                            msg = _localize_recovery_error(exc, request)
                            error_label.text = msg
                            error_label.visible = True
                            if isinstance(exc, ServiceUnavailableError):
                                notify_error(msg, request=request)
                            return
                        except Exception as exc:
                            if AUTH_LOGGER:
                                AUTH_LOGGER.error(f"unexpected error during account recovery confirm: {exc}")
                            msg = extract_error_message(
                                exc,
                                fallback=t("common.error_generic", request=request),
                                request=request,
                            )
                            error_label.text = msg
                            error_label.visible = True
                            notify_error(msg, request=request)
                            return

                        notify_success(t("auth.recover_success", request=request))
                        ui.navigate.to("/signin")

                    new_password_input.on("keydown.enter", handle_confirm)
                    new_password_confirm_input.on("keydown.enter", handle_confirm)

                    ui.button(t("auth.recover_confirm_btn", request=request), on_click=handle_confirm).props(
                        "color=primary no-caps"
                    ).classes("w-full py-2 mb-3")
                    with ui.row().classes("w-full justify-between text-xs text-slate-500"):
                        ui.link(t("auth.recover_again_btn", request=request), "/recover-account").classes(
                            "text-slate-500 hover:text-slate-800 no-underline"
                        )
                        ui.link(t("nav.signin", request=request), "/signin").classes("text-blue-600 no-underline")

            if resolved_token:
                render_confirm_form(resolved_token)
            else:
                render_request_form()
