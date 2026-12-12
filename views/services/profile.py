# import modules
from fastapi import Request
from pydantic import ValidationError
from strelka.authentications import (
    ChangePasswordRequest,
    TwoFactorConfirmRequest,
    TwoFactorDisableRequest,
    TwoFactorSetupRequest,
    is_two_factor_enabled,
)
from strelka.exceptions import ServiceError, ServiceUnavailableError
from strelka.loggers import Logger
from strelka.views import extract_error_message
from schemas.users import UserProfileUpdateRequest, UserWithdrawRequest
from services.auth import signout_all_devices
from services.users import (
    change_password,
    confirm_two_factor,
    disable_two_factor,
    get_my_profile,
    setup_two_factor,
    update_my_profile,
    withdraw_account,
)
from . import (
    confirm_dialog,
    get_request_user,
    loading_scope,
    nicegui_signout,
    notify_error,
    notify_success,
    render_card_skeleton,
    service_layout,
    service_page,
    t,
    ui,
)

AUTH_LOGGER = Logger.loggers.get("auth")


@service_page("/profile", auth_required=True)
async def profile_page(request: Request):
    user = get_request_user(request)
    if user is None:
        return

    with service_layout(title=t("common.brand", request=request), request=request) as layout:
        layout.container.classes("max-w-3xl")
        ui.label(t("profile.title", request=request)).classes("text-2xl font-bold text-slate-900")
        content_container = ui.column().classes("w-full gap-4")

        with content_container:
            render_card_skeleton(lines=5)
            render_card_skeleton(lines=4)

        async def load_profile() -> None:
            try:
                profile = await get_my_profile(user.id)
            except (ServiceError, Exception) as exc:
                if not isinstance(exc, ServiceError) and AUTH_LOGGER:
                    AUTH_LOGGER.error(f"unexpected error loading profile: {exc}")
                msg = extract_error_message(exc, request=request)
                if isinstance(exc, ServiceUnavailableError) or not isinstance(exc, ServiceError):
                    notify_error(msg, request=request)
                content_container.clear()
                with content_container:
                    with ui.card().classes("w-full max-w-xl mx-auto p-6 bg-white border border-slate-200"):
                        ui.label(t("profile.load_error", request=request)).classes("text-lg font-bold text-red-600 mb-2")
                        ui.label(msg).classes("text-sm text-slate-600 mb-4")
                        ui.button(
                            t("profile.go_signin", request=request),
                            on_click=lambda: nicegui_signout("/signin"),
                        ).props("color=primary no-caps")
                return

            content_container.clear()
            with content_container:
                # 1. Profile Edit Card
                with ui.card().classes("w-full p-6 shadow-sm border border-slate-200 bg-white"):
                    ui.label(t("profile.basic_info", request=request)).classes("text-lg font-semibold text-slate-900 mb-4")

                    ui.input(t("fields.email", request=request), value=str(profile.email)).props(
                        "outlined readonly"
                    ).classes("w-full mb-3")
                    nickname_input = ui.input(
                        t("fields.nickname", request=request),
                        value=profile.nickname,
                    ).props("outlined").classes("w-full mb-4")

                    async def handle_update_profile():
                        try:
                            payload = UserProfileUpdateRequest(
                                nickname=(nickname_input.value or "").strip() or None,
                            )
                            with loading_scope(save_profile_btn):
                                updated = await update_my_profile(user.id, payload)
                        except (ValidationError, ServiceError) as exc:
                            notify_error(exc, request=request)
                            return
                        except Exception as exc:
                            if AUTH_LOGGER:
                                AUTH_LOGGER.error(f"unexpected error updating profile: {exc}")
                            notify_error(exc, fallback=t("common.error_generic", request=request), request=request)
                            return

                        nickname_input.value = updated.nickname
                        notify_success(t("profile.saved_msg", request=request))

                    nickname_input.on("keydown.enter", handle_update_profile)

                    with ui.row().classes("w-full justify-between items-center"):
                        ui.label(t("profile.role_label", request=request, role=profile.role)).classes("text-xs text-slate-500")
                        save_profile_btn = ui.button(t("profile.save_info", request=request), on_click=handle_update_profile).props(
                            "color=primary no-caps"
                        )

                # 2. Password Change Card
                with ui.card().classes("w-full p-6 shadow-sm border border-slate-200 bg-white"):
                    ui.label(t("profile.pw_section", request=request)).classes("text-lg font-semibold text-slate-900 mb-1")
                    ui.label(t("profile.pw_notice", request=request)).classes("text-xs text-slate-500 mb-4")

                    current_pw_input = ui.input(
                        t("profile.current_pw", request=request),
                        password=True,
                        password_toggle_button=True,
                    ).props("outlined").classes("w-full mb-3")
                    new_pw_input = ui.input(
                        t("profile.new_pw", request=request),
                        password=True,
                        password_toggle_button=True,
                        on_change=lambda _e: _sync_pw_match(),
                    ).props("outlined").classes("w-full mb-3")
                    new_pw_confirm_input = ui.input(
                        t("profile.new_pw_confirm", request=request),
                        password=True,
                        password_toggle_button=True,
                        on_change=lambda _e: _sync_pw_match(),
                    ).props("outlined").classes("w-full mb-1")

                    match_label = ui.label("").classes("text-xs mb-3")
                    match_label.visible = False

                    def _sync_pw_match(_e=None) -> None:
                        pw_val = new_pw_input.value or ""
                        confirm_val = new_pw_confirm_input.value or ""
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

                    pw_error = ui.label("").classes("text-sm text-red-600 mb-3")
                    pw_error.visible = False

                    async def handle_change_password():
                        pw_error.visible = False
                        new_pw_val = new_pw_input.value or ""
                        new_pw_confirm_val = new_pw_confirm_input.value or ""
                        if new_pw_val != new_pw_confirm_val:
                            pw_error.text = t("auth.password_mismatch", request=request)
                            pw_error.visible = True
                            return

                        try:
                            payload = ChangePasswordRequest(
                                current_password=current_pw_input.value or "",
                                new_password=new_pw_val,
                            )
                            with loading_scope(pw_submit_btn):
                                await change_password(user.id, payload)
                        except (ValidationError, ServiceError) as exc:
                            msg = extract_error_message(exc, request=request)
                            pw_error.text = msg
                            pw_error.visible = True
                            if isinstance(exc, ServiceUnavailableError):
                                notify_error(msg, request=request)
                            return
                        except Exception as exc:
                            if AUTH_LOGGER:
                                AUTH_LOGGER.error(f"unexpected error changing password: {exc}")
                            msg = extract_error_message(exc, fallback=t("common.error_generic", request=request), request=request)
                            pw_error.text = msg
                            pw_error.visible = True
                            notify_error(msg, request=request)
                            return

                        notify_success(t("profile.pw_changed_msg", request=request))
                        nicegui_signout("/signin")

                    for inp in (current_pw_input, new_pw_input, new_pw_confirm_input):
                        inp.on("keydown.enter", handle_change_password)

                    with ui.row().classes("w-full justify-end mt-2"):
                        pw_submit_btn = ui.button(t("profile.pw_submit", request=request), on_click=handle_change_password).props(
                            "color=primary no-caps"
                        )

                # 2b. Two-Factor Authentication (2FA) Card (shown only when settings.AUTH["two_factor_enabled"] is True)
                if is_two_factor_enabled():
                    with ui.card().classes("w-full p-6 shadow-sm border border-slate-200 bg-white"):
                        with ui.row().classes("w-full items-center justify-between gap-2 mb-2"):
                            ui.label(t("profile.two_factor_section", request=request)).classes(
                                "text-lg font-semibold text-slate-900"
                            )
                            if profile.two_factor_enabled:
                                ui.label(t("profile.two_factor_status_on", request=request)).classes(
                                    "text-xs font-semibold px-2.5 py-1 rounded bg-emerald-50 text-emerald-700 border border-emerald-200"
                                )
                            else:
                                ui.label(t("profile.two_factor_status_off", request=request)).classes(
                                    "text-xs font-medium px-2.5 py-1 rounded bg-slate-100 text-slate-600 border border-slate-200"
                                )

                        ui.label(t("profile.two_factor_desc", request=request)).classes("text-xs text-slate-500 mb-4")

                        def open_setup_2fa_dialog():
                            with ui.dialog() as dialog, ui.card().classes("w-full max-w-md p-6"):
                                ui.label(t("profile.two_factor_setup_title", request=request)).classes(
                                    "text-lg font-bold text-slate-900 mb-1"
                                )
                                dialog_body = ui.column().classes("w-full gap-3 mt-2")

                                def render_password_step() -> None:
                                    dialog_body.clear()
                                    with dialog_body:
                                        ui.label(t("profile.two_factor_pw_prompt", request=request)).classes(
                                            "text-sm text-slate-600"
                                        )
                                        pw_input = ui.input(
                                            t("profile.current_pw", request=request),
                                            password=True,
                                            password_toggle_button=True,
                                        ).props("outlined").classes("w-full")
                                        step_err = ui.label("").classes("text-xs text-red-600")
                                        step_err.visible = False

                                        async def submit_pw():
                                            step_err.visible = False
                                            try:
                                                payload = TwoFactorSetupRequest(password=pw_input.value or "")
                                                with loading_scope(next_btn):
                                                    setup_res = await setup_two_factor(user.id, payload)
                                            except (ValidationError, ServiceError) as exc:
                                                msg = extract_error_message(exc, request=request)
                                                step_err.text = msg
                                                step_err.visible = True
                                                if isinstance(exc, ServiceUnavailableError):
                                                    notify_error(msg, request=request)
                                                return
                                            except Exception as exc:
                                                if AUTH_LOGGER:
                                                    AUTH_LOGGER.error(f"unexpected error starting 2FA setup: {exc}")
                                                msg = extract_error_message(
                                                    exc,
                                                    fallback=t("common.error_generic", request=request),
                                                    request=request,
                                                )
                                                step_err.text = msg
                                                step_err.visible = True
                                                notify_error(msg, request=request)
                                                return

                                            render_qr_step(setup_res)

                                        pw_input.on("keydown.enter", submit_pw)
                                        with ui.row().classes("w-full justify-end gap-2 mt-2"):
                                            ui.button(t("common.cancel", request=request), on_click=dialog.close).props(
                                                "flat color=grey-7 no-caps"
                                            )
                                            next_btn = ui.button(
                                                t("common.confirm", request=request),
                                                on_click=submit_pw,
                                            ).props("color=primary no-caps")

                                def render_qr_step(setup_res) -> None:
                                    dialog_body.clear()
                                    with dialog_body:
                                        ui.label(t("profile.two_factor_qr_instruction", request=request)).classes(
                                            "text-sm text-slate-600"
                                        )
                                        with ui.row().classes("w-full justify-center my-1"):
                                            ui.image(setup_res.qr_data_uri).classes(
                                                "w-44 h-44 border border-slate-200 rounded-lg p-2 bg-white"
                                            )
                                        ui.input(
                                            t("profile.two_factor_manual_key", request=request),
                                            value=setup_res.secret,
                                        ).props("outlined dense readonly").classes("w-full font-mono text-xs")
                                        code_input = ui.input(
                                            t("auth.two_factor_code_label", request=request),
                                            placeholder="123456",
                                        ).props("outlined maxlength=12 inputmode=numeric autocomplete=one-time-code").classes(
                                            "w-full"
                                        )
                                        step_err = ui.label("").classes("text-xs text-red-600")
                                        step_err.visible = False

                                        async def submit_confirm():
                                            step_err.visible = False
                                            try:
                                                payload = TwoFactorConfirmRequest(code=(code_input.value or "").strip())
                                                with loading_scope(confirm_btn):
                                                    await confirm_two_factor(user.id, payload)
                                            except (ValidationError, ServiceError) as exc:
                                                msg = extract_error_message(exc, request=request)
                                                step_err.text = msg
                                                step_err.visible = True
                                                if isinstance(exc, ServiceUnavailableError):
                                                    notify_error(msg, request=request)
                                                return
                                            except Exception as exc:
                                                if AUTH_LOGGER:
                                                    AUTH_LOGGER.error(f"unexpected error confirming 2FA setup: {exc}")
                                                msg = extract_error_message(
                                                    exc,
                                                    fallback=t("common.error_generic", request=request),
                                                    request=request,
                                                )
                                                step_err.text = msg
                                                step_err.visible = True
                                                notify_error(msg, request=request)
                                                return

                                            dialog.close()
                                            notify_success(t("profile.two_factor_enabled_msg", request=request))
                                            await load_profile()

                                        code_input.on("keydown.enter", submit_confirm)
                                        with ui.row().classes("w-full justify-end gap-2 mt-2"):
                                            ui.button(t("common.cancel", request=request), on_click=dialog.close).props(
                                                "flat color=grey-7 no-caps"
                                            )
                                            confirm_btn = ui.button(
                                                t("profile.two_factor_activate_btn", request=request),
                                                on_click=submit_confirm,
                                            ).props("color=primary no-caps")

                                render_password_step()

                            dialog.open()

                        def open_disable_2fa_dialog():
                            with ui.dialog() as dialog, ui.card().classes("w-full max-w-md p-6"):
                                ui.label(t("profile.two_factor_disable_title", request=request)).classes(
                                    "text-lg font-bold text-slate-900 mb-1"
                                )
                                ui.label(t("profile.two_factor_disable_desc", request=request)).classes(
                                    "text-sm text-slate-600 mb-3 whitespace-pre-line"
                                )
                                pw_input = ui.input(
                                    t("profile.current_pw", request=request),
                                    password=True,
                                    password_toggle_button=True,
                                ).props("outlined").classes("w-full mb-3")
                                code_input = ui.input(
                                    t("auth.two_factor_code_label", request=request),
                                    placeholder="123456",
                                ).props("outlined maxlength=12 inputmode=numeric autocomplete=one-time-code").classes(
                                    "w-full mb-2"
                                )
                                step_err = ui.label("").classes("text-xs text-red-600 mb-2")
                                step_err.visible = False

                                async def submit_disable():
                                    step_err.visible = False
                                    try:
                                        payload = TwoFactorDisableRequest(
                                            password=pw_input.value or "",
                                            code=(code_input.value or "").strip(),
                                        )
                                        with loading_scope(disable_confirm_btn):
                                            await disable_two_factor(user.id, payload)
                                    except (ValidationError, ServiceError) as exc:
                                        msg = extract_error_message(exc, request=request)
                                        step_err.text = msg
                                        step_err.visible = True
                                        if isinstance(exc, ServiceUnavailableError):
                                            notify_error(msg, request=request)
                                        return
                                    except Exception as exc:
                                        if AUTH_LOGGER:
                                            AUTH_LOGGER.error(f"unexpected error disabling 2FA: {exc}")
                                        msg = extract_error_message(
                                            exc,
                                            fallback=t("common.error_generic", request=request),
                                            request=request,
                                        )
                                        step_err.text = msg
                                        step_err.visible = True
                                        notify_error(msg, request=request)
                                        return

                                    dialog.close()
                                    notify_success(t("profile.two_factor_disabled_msg", request=request))
                                    nicegui_signout("/signin")

                                code_input.on("keydown.enter", submit_disable)
                                with ui.row().classes("w-full justify-end gap-2 mt-2"):
                                    ui.button(t("common.cancel", request=request), on_click=dialog.close).props(
                                        "flat color=grey-7 no-caps"
                                    )
                                    disable_confirm_btn = ui.button(
                                        t("profile.two_factor_disable_btn", request=request),
                                        on_click=submit_disable,
                                    ).props("color=negative no-caps")

                            dialog.open()

                        with ui.row().classes("w-full items-center justify-between gap-4 flex-wrap"):
                            if profile.two_factor_enabled:
                                enabled_at_text = (
                                    profile.two_factor_enabled_at.strftime("%Y-%m-%d %H:%M")
                                    if profile.two_factor_enabled_at
                                    else "-"
                                )
                                ui.label(
                                    t("profile.two_factor_enabled_since", request=request, dt=enabled_at_text)
                                ).classes("text-xs text-slate-600")
                                ui.button(
                                    t("profile.two_factor_disable_btn", request=request),
                                    on_click=open_disable_2fa_dialog,
                                ).props("outline color=negative no-caps")
                            else:
                                ui.label(t("profile.two_factor_setup_hint", request=request)).classes(
                                    "text-xs text-slate-600"
                                )
                                ui.button(
                                    t("profile.two_factor_enable_btn", request=request),
                                    on_click=open_setup_2fa_dialog,
                                ).props("color=primary no-caps")

                # 3. Session Management Card (Orange Border)
                with ui.card().classes("w-full p-6 shadow-sm border-2 border-orange-400 bg-white"):
                    ui.label(t("profile.session_section", request=request)).classes("text-lg font-semibold text-orange-700 mb-3")

                    async def handle_signout_all():
                        confirmed = await confirm_dialog(
                            t("profile.session_confirm_title", request=request),
                            t("profile.session_confirm_msg", request=request),
                            confirm_label=t("profile.session_btn", request=request),
                            confirm_color="warning",
                        )
                        if not confirmed:
                            return
                        try:
                            with loading_scope(session_btn):
                                await signout_all_devices(user.id)
                        except ServiceError as exc:
                            notify_error(exc, request=request)
                            return
                        except Exception as exc:
                            if AUTH_LOGGER:
                                AUTH_LOGGER.error(f"unexpected error signing out all devices: {exc}")
                            notify_error(exc, fallback=t("common.error_generic", request=request), request=request)
                            return
                        notify_success(t("profile.session_done", request=request))
                        nicegui_signout("/signin")

                    with ui.row().classes("w-full items-center justify-between gap-4 flex-wrap"):
                        with ui.column().classes("gap-1 flex-1 min-w-[220px]"):
                            ui.label(t("profile.session_title", request=request)).classes("text-sm font-medium text-slate-800")
                            ui.label(t("profile.session_desc", request=request)).classes("text-xs text-slate-600")
                        session_btn = ui.button(t("profile.session_btn", request=request), on_click=handle_signout_all).props(
                            "outline color=orange no-caps"
                        )

                # 4. Account Withdrawal Card (Red Border + Pink Background + Dialog Confirmation)
                with ui.card().classes("w-full p-6 shadow-sm border-2 border-red-400 bg-rose-50"):
                    ui.label(t("profile.withdraw_section", request=request)).classes("text-lg font-semibold text-red-700 mb-3")

                    def open_withdraw_dialog():
                        with ui.dialog() as dialog, ui.card().classes("w-full max-w-md p-6 border border-red-200"):
                            ui.label(t("profile.withdraw_dialog_title", request=request)).classes(
                                "text-lg font-bold text-red-700 mb-2"
                            )
                            ui.label(t("profile.withdraw_dialog_desc", request=request)).classes(
                                "text-sm text-slate-600 mb-4 whitespace-pre-line"
                            )

                            dialog_pw_input = ui.input(
                                t("profile.current_pw", request=request),
                                password=True,
                                password_toggle_button=True,
                            ).props("outlined").classes("w-full mb-2")

                            dialog_error = ui.label("").classes("text-xs text-red-600 mb-3")
                            dialog_error.visible = False

                            async def submit_withdraw():
                                dialog_error.visible = False
                                try:
                                    payload = UserWithdrawRequest(password=dialog_pw_input.value or "")
                                    with loading_scope(withdraw_submit_btn):
                                        await withdraw_account(user.id, payload)
                                except (ValidationError, ServiceError) as exc:
                                    msg = extract_error_message(exc, request=request)
                                    dialog_error.text = msg
                                    dialog_error.visible = True
                                    if isinstance(exc, ServiceUnavailableError):
                                        notify_error(msg, request=request)
                                    return
                                except Exception as exc:
                                    if AUTH_LOGGER:
                                        AUTH_LOGGER.error(f"unexpected error withdrawing account: {exc}")
                                    msg = extract_error_message(
                                        exc,
                                        fallback=t("common.error_generic", request=request),
                                        request=request,
                                    )
                                    dialog_error.text = msg
                                    dialog_error.visible = True
                                    notify_error(msg, request=request)
                                    return

                                dialog.close()
                                notify_success(t("profile.withdraw_success_msg", request=request))
                                nicegui_signout("/signin")

                            dialog_pw_input.on("keydown.enter", submit_withdraw)

                            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                                ui.button(t("common.cancel", request=request), on_click=dialog.close).props(
                                    "flat color=grey-7 no-caps"
                                )
                                withdraw_submit_btn = ui.button(
                                    t("profile.withdraw_confirm_btn", request=request),
                                    on_click=submit_withdraw,
                                ).props("color=negative no-caps")

                        dialog.open()

                    with ui.row().classes("w-full items-center justify-between gap-4 flex-wrap"):
                        with ui.column().classes("gap-1 flex-1 min-w-[220px]"):
                            ui.label(t("profile.withdraw_notice_title", request=request)).classes(
                                "text-sm font-medium text-red-800"
                            )
                            ui.label(t("profile.withdraw_notice_desc", request=request)).classes("text-xs text-red-700/80")
                        ui.button(t("profile.withdraw_btn", request=request), on_click=open_withdraw_dialog).props(
                            "color=negative no-caps"
                        )

        ui.timer(0.01, load_profile, once=True)
