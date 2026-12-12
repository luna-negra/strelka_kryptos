# import modules
from fastapi import Request
from pydantic import ValidationError
from strelka.authentications import (
    TwoFactorResetConfirmRequest,
    TwoFactorResetRequest,
    is_two_factor_enabled,
)
from strelka.exceptions import ServiceError, ServiceUnavailableError
from strelka.loggers import Logger
from strelka.views import extract_error_message
from services.auth import (
    confirm_two_factor_reset,
    request_two_factor_reset,
)
from . import (
    loading_scope,
    nicegui_signout,
    notify_error,
    notify_info,
    notify_success,
    service_layout,
    service_page,
    t,
    ui,
)

AUTH_LOGGER = Logger.loggers.get("auth")


@service_page("/disable-2fa")
def disable_two_factor_page(request: Request, token: str = ""):
    resolved_token = token.strip()
    two_factor_app_enabled = is_two_factor_enabled()

    with service_layout(title=t("common.brand", request=request), request=request, show_footer=False) as layout:
        layout.container.classes("items-center justify-center min-h-[75vh]")

        with ui.card().classes("w-full max-w-md p-8 shadow-sm border border-slate-200 bg-white") as card:
            def render_disabled_notice() -> None:
                card.clear()
                with card:
                    ui.label(t("auth.disable_2fa_title", request=request)).classes(
                        "text-2xl font-bold text-slate-900 mb-2"
                    )
                    ui.label(t("auth.two_factor_app_disabled", request=request)).classes(
                        "text-sm text-slate-600 mb-5"
                    )
                    ui.link(t("auth.back_to_signin", request=request), "/signin").classes(
                        "text-sm text-blue-600 no-underline"
                    )

            def render_request_form() -> None:
                card.clear()
                with card:
                    ui.label(t("auth.disable_2fa_title", request=request)).classes(
                        "text-2xl font-bold text-slate-900 mb-1"
                    )
                    ui.label(t("auth.disable_2fa_subtitle", request=request)).classes("text-sm text-slate-500 mb-5")

                    email_input = ui.input(t("fields.email", request=request)).props(
                        "type=email outlined"
                    ).classes("w-full mb-3")
                    password_input = ui.input(
                        t("fields.password", request=request),
                        password=True,
                        password_toggle_button=True,
                    ).props("outlined").classes("w-full mb-3")

                    error_label = ui.label("").classes("text-sm text-red-600 mb-3")
                    error_label.visible = False

                    async def handle_request():
                        error_label.visible = False
                        try:
                            payload = TwoFactorResetRequest(
                                email=(email_input.value or "").strip(),
                                password=password_input.value or "",
                            )
                            with loading_scope(submit_btn):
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
                                AUTH_LOGGER.error(f"unexpected error during 2FA reset request: {exc}")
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

                    email_input.on("keydown.enter", handle_request)
                    password_input.on("keydown.enter", handle_request)

                    submit_btn = ui.button(
                        t("auth.disable_2fa_request_btn", request=request),
                        on_click=handle_request,
                    ).props("color=primary no-caps").classes("w-full py-2 mb-3")
                    with ui.row().classes("w-full justify-start text-xs text-slate-500"):
                        ui.link(t("auth.back_to_signin", request=request), "/signin").classes(
                            "text-slate-500 hover:text-slate-800 no-underline"
                        )

            def render_confirm_form(url_token: str) -> None:
                card.clear()
                with card:
                    ui.label(t("auth.disable_2fa_confirm_title", request=request)).classes(
                        "text-2xl font-bold text-slate-900 mb-1"
                    )
                    ui.label(t("auth.disable_2fa_confirm_subtitle", request=request)).classes(
                        "text-sm text-slate-500 mb-5 whitespace-pre-line"
                    )

                    error_label = ui.label("").classes("text-sm text-red-600 mb-3")
                    error_label.visible = False

                    async def handle_confirm():
                        error_label.visible = False
                        try:
                            payload = TwoFactorResetConfirmRequest(token=url_token)
                            with loading_scope(confirm_btn):
                                await confirm_two_factor_reset(payload)
                        except (ValidationError, ServiceError) as exc:
                            msg = extract_error_message(exc, request=request)
                            error_label.text = msg
                            error_label.visible = True
                            if isinstance(exc, ServiceUnavailableError):
                                notify_error(msg, request=request)
                            return
                        except Exception as exc:
                            if AUTH_LOGGER:
                                AUTH_LOGGER.error(f"unexpected error during 2FA reset confirm: {exc}")
                            msg = extract_error_message(
                                exc,
                                fallback=t("common.error_generic", request=request),
                                request=request,
                            )
                            error_label.text = msg
                            error_label.visible = True
                            notify_error(msg, request=request)
                            return

                        notify_success(t("auth.disable_2fa_success", request=request))
                        nicegui_signout("/signin")

                    confirm_btn = ui.button(
                        t("auth.disable_2fa_confirm_btn", request=request),
                        on_click=handle_confirm,
                    ).props("color=negative no-caps").classes("w-full py-2 mb-3")
                    with ui.row().classes("w-full justify-between text-xs text-slate-500"):
                        ui.link(t("auth.disable_2fa_again_btn", request=request), "/disable-2fa").classes(
                            "text-slate-500 hover:text-slate-800 no-underline"
                        )
                        ui.link(t("nav.signin", request=request), "/signin").classes("text-blue-600 no-underline")

            if resolved_token:
                render_confirm_form(resolved_token)
            elif not two_factor_app_enabled:
                render_disabled_notice()
            else:
                render_request_form()
