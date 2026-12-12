# import modules
from fastapi import Request
from strelka.authentications import is_two_factor_enabled
from strelka.exceptions import ServiceError, ServiceUnavailableError
from strelka.loggers import Logger
from strelka.views import extract_error_message
from services.users import get_my_profile
from . import (
    get_request_user,
    loading_scope,
    nicegui_signout,
    notify_error,
    render_card_skeleton,
    render_kpi_skeleton,
    service_dashboard_layout,
    service_page,
    t,
    ui,
)

AUTH_LOGGER = Logger.loggers.get("auth")


@service_page("/dashboard", auth_required=True)
async def service_dashboard_page(request: Request):
    user = get_request_user(request)
    if user is None:
        return

    with service_dashboard_layout(title=t("dashboard.service_title", request=request), request=request):
        with ui.row().classes("w-full items-center justify-between gap-3 flex-wrap"):
            ui.label(t("dashboard.service_heading", request=request)).classes("text-2xl font-bold text-slate-900")
            refresh_btn = ui.button(
                t("dashboard.refresh_btn", request=request),
                icon="refresh",
            ).props("outline dense no-caps color=grey-7")

        kpi_row = ui.row().classes("w-full gap-4 flex-wrap")
        detail_container = ui.column().classes("w-full gap-4")

        def render_skeletons() -> None:
            render_kpi_skeleton(3, min_width="200px", show_subtitle=False, container=kpi_row)
            render_card_skeleton(lines=5, container=detail_container)

        async def load_profile() -> None:
            try:
                with loading_scope(refresh_btn):
                    profile = await get_my_profile(user.id)
            except (ServiceError, Exception) as exc:
                if not isinstance(exc, ServiceError) and AUTH_LOGGER:
                    AUTH_LOGGER.error(f"unexpected error loading service dashboard: {exc}")
                msg = extract_error_message(exc, request=request)
                if isinstance(exc, ServiceUnavailableError) or not isinstance(exc, ServiceError):
                    notify_error(msg, request=request)
                kpi_row.clear()
                kpi_row.visible = False
                detail_container.clear()
                with detail_container:
                    with ui.card().classes("w-full max-w-xl mx-auto p-6 bg-white border border-slate-200"):
                        ui.label(t("profile.load_error", request=request)).classes(
                            "text-lg font-bold text-red-600 mb-2"
                        )
                        ui.label(msg).classes("text-sm text-slate-600 mb-4")
                        ui.button(
                            t("profile.go_signin", request=request),
                            on_click=lambda: nicegui_signout("/signin"),
                        ).props("color=primary no-caps")
                return

            kpi_row.visible = True
            kpi_row.clear()
            with kpi_row:
                with ui.card().classes("flex-1 min-w-[200px] p-5 bg-white border border-slate-200 shadow-sm"):
                    ui.label(t("fields.nickname", request=request)).classes("text-xs font-medium text-slate-500 mb-1")
                    ui.label(profile.nickname).classes("text-xl font-bold text-slate-900")

                with ui.card().classes("flex-1 min-w-[200px] p-5 bg-white border border-slate-200 shadow-sm"):
                    ui.label(t("fields.role", request=request)).classes("text-xs font-medium text-slate-500 mb-1")
                    ui.label(profile.role).classes("text-xl font-bold text-blue-600")

                with ui.card().classes("flex-1 min-w-[200px] p-5 bg-white border border-slate-200 shadow-sm"):
                    ui.label(t("fields.is_active", request=request)).classes("text-xs font-medium text-slate-500 mb-1")
                    status_text = (
                        t("admin_users.active_opt", request=request)
                        if profile.is_active
                        else t("admin_users.inactive_opt", request=request)
                    )
                    status_color = "text-emerald-600" if profile.is_active else "text-amber-600"
                    ui.label(status_text).classes(f"text-xl font-bold {status_color}")

            detail_container.clear()
            with detail_container:
                with ui.card().classes("w-full p-6 bg-white border border-slate-200 shadow-sm"):
                    ui.label(t("dashboard.account_info", request=request)).classes(
                        "text-lg font-semibold text-slate-900 mb-4"
                    )
                    with ui.column().classes("w-full gap-2 text-sm text-slate-700"):
                        ui.label(f"{t('fields.email', request=request)}: {profile.email}")
                        ui.label(
                            f"{t('fields.created_at', request=request)}: {profile.created_at.strftime('%Y-%m-%d %H:%M')}"
                        )
                        last_access = (
                            profile.last_access_dt.strftime("%Y-%m-%d %H:%M") if profile.last_access_dt else "-"
                        )
                        ui.label(f"{t('fields.last_access_dt', request=request)}: {last_access}")
                        if is_two_factor_enabled():
                            tfa_text = (
                                t("profile.two_factor_status_on", request=request)
                                if profile.two_factor_enabled
                                else t("profile.two_factor_status_off", request=request)
                            )
                            ui.label(f"{t('fields.two_factor_enabled', request=request)}: {tfa_text}")

                    ui.separator().classes("my-4")
                    ui.label(t("dashboard.permissions_label", request=request)).classes(
                        "text-sm font-semibold text-slate-800 mb-2"
                    )
                    if profile.permissions:
                        with ui.row().classes("gap-2 flex-wrap"):
                            for perm in profile.permissions:
                                ui.label(perm).classes(
                                    "text-xs font-medium bg-slate-100 text-slate-700 px-2.5 py-1 rounded border border-slate-200"
                                )
                    else:
                        ui.label(t("dashboard.no_permissions", request=request)).classes("text-xs text-slate-400")

        refresh_btn.on_click(load_profile)
        render_skeletons()
        ui.timer(0.01, load_profile, once=True)
