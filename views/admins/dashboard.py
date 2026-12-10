# import modules
from fastapi import Request
from strelka.exceptions import ServiceError
from strelka.middlewares.access_control import get_access_control_dashboard_metrics
from services.admin_dashboard import (
    get_admin_dashboard_overview,
    get_audit_anomaly_metrics,
    get_security_and_account_summary,
    get_system_health_overview,
)
from . import (
    KpiCardItem,
    admin_layout,
    admin_page,
    loading_scope,
    notify_error,
    render_card_skeleton,
    render_kpi_cards,
    render_kpi_skeleton,
    t,
    ui,
)


def _metric_color(percent: float | None, *, normal: str = "text-blue-600") -> str:
    if percent is None:
        return "text-slate-400"
    if percent >= 90.0:
        return "text-rose-600"
    if percent >= 75.0:
        return "text-amber-600"
    return normal


def _gauge_color(percent: float | None, *, normal: str = "blue-6") -> str:
    if percent is None:
        return "grey-5"
    if percent >= 90.0:
        return "red-6"
    if percent >= 75.0:
        return "amber-7"
    return normal


@admin_page("/")
async def admin_dashboard_page(request: Request):
    state = {
        "anomaly_window_hours": 24,
        "auto_block_window_hours": 24,
        "security_summary": None,
        "refreshing_system": False,
        "initial_loaded": False,
    }

    with admin_layout(title=t("dashboard.admin_title", request=request), request=request):
        with ui.row().classes("w-full items-center justify-between gap-3 flex-wrap"):
            ui.label(t("dashboard.admin_heading", request=request)).classes("text-2xl font-bold text-slate-900")
            with ui.row().classes("items-center gap-2 flex-wrap"):
                auto_refresh_select = ui.select(
                    options={
                        "off": t("dashboard.auto_refresh_off", request=request),
                        "5": t("dashboard.auto_refresh_5s", request=request),
                        "10": t("dashboard.auto_refresh_10s", request=request),
                        "30": t("dashboard.auto_refresh_30s", request=request),
                    },
                    value="off",
                    label=t("dashboard.auto_refresh_label", request=request),
                ).props("outlined dense").classes("w-36")
                refresh_btn = ui.button(
                    t("dashboard.refresh_btn", request=request),
                    icon="refresh",
                ).props("outline dense no-caps color=grey-7")

        # ------------------------------------------------------------------
        # Row 1: System Status (CPU, Memory, Multi-line DB Connections)
        # ------------------------------------------------------------------
        ui.label(t("dashboard.system_section", request=request)).classes(
            "text-sm font-semibold text-slate-700 mt-1"
        )
        system_row = ui.row().classes("w-full gap-4 flex-wrap items-stretch")

        # ------------------------------------------------------------------
        # Row 2: Security Anomalies & Account Status (KPI Cards)
        # ------------------------------------------------------------------
        ui.label(t("dashboard.security_section", request=request)).classes(
            "text-sm font-semibold text-slate-700 mt-2"
        )
        security_container = ui.column().classes("w-full gap-4")

        # ------------------------------------------------------------------
        # Row 3: Custom Operations Area (Project-specific menu KPIs / widgets)
        # ------------------------------------------------------------------
        ui.label(t("dashboard.custom_section", request=request)).classes(
            "text-sm font-semibold text-slate-700 mt-2"
        )
        custom_section_row = ui.row().classes("w-full gap-4 flex-wrap")
        with custom_section_row:
            # Replace or extend this slot with domain-specific KPIs (`render_kpi_cards`)
            # or custom charts/tables for newly added admin menus.
            with ui.card().classes("w-full p-5 bg-slate-50 border border-dashed border-slate-300 shadow-none"):
                ui.label(t("dashboard.custom_placeholder_title", request=request)).classes(
                    "text-sm font-semibold text-slate-700"
                )
                ui.label(t("dashboard.custom_placeholder_desc", request=request)).classes(
                    "text-xs text-slate-500 mt-1"
                )

        def render_initial_skeletons() -> None:
            system_row.clear()
            with system_row:
                render_card_skeleton(
                    lines=2,
                    show_circle=True,
                    card_classes="flex-1 min-w-[240px] p-5 bg-white border border-slate-200 shadow-sm",
                )
                render_card_skeleton(
                    lines=2,
                    show_circle=True,
                    card_classes="flex-1 min-w-[240px] p-5 bg-white border border-slate-200 shadow-sm",
                )
                render_card_skeleton(
                    lines=3,
                    show_circle=False,
                    card_classes="flex-1 min-w-[260px] p-5 bg-white border border-slate-200 shadow-sm",
                )

            security_container.clear()
            with security_container:
                grid_cls = "w-full grid grid-cols-1 md:grid-cols-3 gap-4 items-stretch"
                card_cls = "w-full h-full p-5 bg-white border border-slate-200 shadow-sm"
                render_kpi_skeleton(3, grid_classes=grid_cls, card_classes=card_cls)
                render_kpi_skeleton(3, grid_classes=grid_cls, card_classes=card_cls)

        def render_system_row(sys_metrics, databases) -> None:
            system_row.clear()
            with system_row:
                # 1-1) CPU Card (text left + circular gauge right)
                with ui.card().classes("flex-1 min-w-[240px] p-5 bg-white border border-slate-200 shadow-sm"):
                    with ui.row().classes("w-full items-center justify-between gap-4 no-wrap"):
                        with ui.column().classes("gap-0.5"):
                            ui.label(t("dashboard.cpu_usage", request=request)).classes(
                                "text-xs font-medium text-slate-500 mb-1"
                            )
                            cpu_val = f"{sys_metrics.cpu_percent:.1f}%" if sys_metrics.cpu_percent is not None else "-"
                            ui.label(cpu_val).classes(
                                f"text-3xl font-bold {_metric_color(sys_metrics.cpu_percent, normal='text-emerald-600')}"
                            )
                            if sys_metrics.psutil_available and sys_metrics.cpu_count is not None:
                                ui.label(
                                    t("dashboard.cpu_cores", request=request, cores=sys_metrics.cpu_count)
                                ).classes("text-[11px] text-slate-400 mt-1")
                            else:
                                ui.label(t("dashboard.psutil_unavailable", request=request)).classes(
                                    "text-[11px] text-slate-400 mt-1"
                                )
                        cpu_gauge_val = (
                            max(0.0, min(100.0, float(sys_metrics.cpu_percent)))
                            if sys_metrics.cpu_percent is not None
                            else 0.0
                        )
                        ui.circular_progress(
                            value=cpu_gauge_val,
                            min=0.0,
                            max=100.0,
                            size="64px",
                            show_value=False,
                            color=_gauge_color(sys_metrics.cpu_percent, normal="green-6"),
                        ).props("thickness=0.22 track-color=grey-3")

                # 1-2) Memory Card (text left + circular gauge right)
                with ui.card().classes("flex-1 min-w-[240px] p-5 bg-white border border-slate-200 shadow-sm"):
                    with ui.row().classes("w-full items-center justify-between gap-4 no-wrap"):
                        with ui.column().classes("gap-0.5"):
                            ui.label(t("dashboard.memory_usage", request=request)).classes(
                                "text-xs font-medium text-slate-500 mb-1"
                            )
                            mem_val = (
                                f"{sys_metrics.memory_percent:.1f}%"
                                if sys_metrics.memory_percent is not None
                                else "-"
                            )
                            ui.label(mem_val).classes(
                                f"text-3xl font-bold {_metric_color(sys_metrics.memory_percent, normal='text-blue-600')}"
                            )
                            if (
                                sys_metrics.psutil_available
                                and sys_metrics.memory_used_mb is not None
                                and sys_metrics.memory_total_mb is not None
                            ):
                                src_label = (
                                    t("dashboard.memory_source_cgroup", request=request)
                                    if sys_metrics.memory_source == "cgroup"
                                    else t("dashboard.memory_source_host", request=request)
                                )
                                ui.label(
                                    t(
                                        "dashboard.memory_detail",
                                        request=request,
                                        used=f"{sys_metrics.memory_used_mb:,.0f}",
                                        total=f"{sys_metrics.memory_total_mb:,.0f}",
                                        source=src_label,
                                    )
                                ).classes("text-[11px] text-slate-400 mt-1")
                            else:
                                ui.label(t("dashboard.psutil_unavailable", request=request)).classes(
                                    "text-[11px] text-slate-400 mt-1"
                                )
                        mem_gauge_val = (
                            max(0.0, min(100.0, float(sys_metrics.memory_percent)))
                            if sys_metrics.memory_percent is not None
                            else 0.0
                        )
                        ui.circular_progress(
                            value=mem_gauge_val,
                            min=0.0,
                            max=100.0,
                            size="64px",
                            show_value=False,
                            color=_gauge_color(sys_metrics.memory_percent, normal="blue-6"),
                        ).props("thickness=0.22 track-color=grey-3")

                # 1-3) DB Connections Card (1 line per configured DB, or "연결 DB 없음")
                with ui.card().classes("flex-1 min-w-[260px] p-5 bg-white border border-slate-200 shadow-sm"):
                    ui.label(t("dashboard.db_status", request=request)).classes(
                        "text-xs font-medium text-slate-500 mb-2"
                    )
                    if not databases:
                        ui.label(t("dashboard.no_db_configured", request=request)).classes(
                            "text-sm font-medium text-slate-400 mt-1"
                        )
                    else:
                        with ui.column().classes("w-full gap-1.5"):
                            for db_item in databases:
                                state_text = (
                                    f"{t('dashboard.db_connected', request=request)} ({db_item.latency_ms:.1f}ms)"
                                    if db_item.connected and db_item.latency_ms is not None
                                    else (
                                        t("dashboard.db_connected", request=request)
                                        if db_item.connected
                                        else t("dashboard.db_disconnected", request=request)
                                    )
                                )
                                state_cls = (
                                    "text-xs font-semibold text-emerald-600"
                                    if db_item.connected
                                    else "text-xs font-semibold text-rose-600"
                                )
                                db_meta = (
                                    f"{db_item.db_type} · {db_item.mode}"
                                    if getattr(db_item, "mode", None) and db_item.mode not in {"standalone", "sqlite_file"}
                                    else str(db_item.db_type)
                                )
                                with ui.row().classes("w-full items-center justify-between gap-2"):
                                    ui.label(f"{db_item.alias} ({db_meta})").classes(
                                        "text-xs font-medium text-slate-700"
                                    )
                                    ui.label(state_text).classes(state_cls)

        async def on_anomaly_window_change(e) -> None:
            new_hours = int(e.value or 24)
            if new_hours == state["anomaly_window_hours"]:
                return
            state["anomaly_window_hours"] = new_hours
            sec = state["security_summary"]
            if sec is None:
                await refresh_security_only()
                return
            try:
                with loading_scope(getattr(e, "sender", None)):
                    audit_metrics = await get_audit_anomaly_metrics(window_hours=new_hours)
            except ServiceError as exc:
                notify_error(exc, request=request)
                return
            except Exception as exc:
                notify_error(exc, request=request)
                return

            sec.audit_connected = bool(audit_metrics.get("audit_connected", False))
            sec.audit_fallback_pending_count = int(audit_metrics.get("audit_fallback_pending_count") or 0)
            sec.audit_fallback_bytes = int(audit_metrics.get("audit_fallback_bytes") or 0)
            sec.window_hours = int(audit_metrics.get("window_hours") or new_hours)
            sec.anomaly_total = int(audit_metrics.get("anomaly_total") or 0)
            sec.client_error_count = int(audit_metrics.get("client_error_count") or 0)
            sec.server_error_count = int(audit_metrics.get("server_error_count") or 0)
            sec.auth_denied_count = int(audit_metrics.get("auth_denied_count") or 0)
            render_security_row(sec)

        async def on_auto_block_window_change(e) -> None:
            new_hours = int(e.value or 24)
            if new_hours == state["auto_block_window_hours"]:
                return
            state["auto_block_window_hours"] = new_hours
            sec = state["security_summary"]
            if sec is None:
                await refresh_security_only()
                return
            try:
                with loading_scope(getattr(e, "sender", None)):
                    ac_metrics = await get_access_control_dashboard_metrics(window_hours=new_hours)
            except ServiceError as exc:
                notify_error(exc, request=request)
                return
            except Exception as exc:
                notify_error(exc, request=request)
                return

            sec.access_control_connected = bool(ac_metrics.get("cache_connected", False))
            sec.auto_block_window_hours = int(ac_metrics.get("window_hours") or new_hours)
            sec.auto_blocked_ips_in_window = int(ac_metrics.get("auto_blocked_ips_in_window") or 0)
            sec.auto_block_events_in_window = int(ac_metrics.get("auto_block_events_in_window") or 0)
            sec.active_blocked_ips = int(ac_metrics.get("active_blocked_ips") or 0)
            sec.suspicious_ips = int(ac_metrics.get("suspicious_ips") or 0)
            sec.access_control_window_seconds = int(ac_metrics.get("window_seconds") or 60)
            render_security_row(sec)

        def render_security_row(sec) -> None:
            state["security_summary"] = sec
            window_options = {
                "1": t("dashboard.window_1h", request=request),
                "6": t("dashboard.window_6h", request=request),
                "24": t("dashboard.window_24h", request=request),
                "168": t("dashboard.window_7d", request=request),
            }

            if sec.audit_connected:
                anomaly_value = f"{sec.anomaly_total:,}"
                anomaly_color = (
                    "text-rose-600"
                    if sec.server_error_count > 0
                    else ("text-amber-600" if sec.anomaly_total > 0 else "text-emerald-600")
                )
                anomaly_sub = t(
                    "dashboard.security_anomalies_detail",
                    request=request,
                    denied=f"{sec.auth_denied_count:,}",
                    c4xx=f"{sec.client_error_count:,}",
                    c5xx=f"{sec.server_error_count:,}",
                )
                anomaly_href = f"/admins/audit-logs?status_group=errors&hours={state['anomaly_window_hours']}"
            else:
                anomaly_value = "-"
                anomaly_color = "text-slate-400"
                anomaly_sub = t("dashboard.audit_not_connected", request=request)
                anomaly_href = "/admins/audit-logs"

            ac_connected = bool(getattr(sec, "access_control_connected", False))
            auto_blocked_ips = int(getattr(sec, "auto_blocked_ips_in_window", 0) or 0)
            auto_block_events = int(getattr(sec, "auto_block_events_in_window", 0) or 0)
            active_blocked_ips = int(getattr(sec, "active_blocked_ips", 0) or 0)
            suspicious_ips = int(getattr(sec, "suspicious_ips", 0) or 0)
            ac_window_sec = int(getattr(sec, "access_control_window_seconds", 60) or 60)

            auto_block_value = f"{auto_blocked_ips:,}" if ac_connected else "-"
            auto_block_color = (
                "text-rose-600"
                if auto_blocked_ips > 0
                else ("text-slate-900" if ac_connected else "text-slate-400")
            )
            auto_block_sub = (
                t(
                    "dashboard.auto_blocked_ips_detail",
                    request=request,
                    events=f"{auto_block_events:,}",
                    active=f"{active_blocked_ips:,}",
                )
                if ac_connected
                else t("dashboard.cache_not_connected", request=request)
            )

            suspicious_value = f"{suspicious_ips:,}" if ac_connected else "-"
            suspicious_color = (
                "text-amber-600"
                if suspicious_ips > 0
                else ("text-slate-900" if ac_connected else "text-slate-400")
            )
            suspicious_sub = (
                t("dashboard.suspicious_ips_detail", request=request, seconds=ac_window_sec)
                if ac_connected
                else t("dashboard.cache_not_connected", request=request)
            )

            card_cls = (
                "w-full h-full p-5 bg-white border border-slate-200 shadow-sm "
                "flex flex-col justify-between cursor-pointer hover:border-blue-400 transition-colors"
            )

            security_container.clear()
            with security_container:
                # Row 2-A: Security Anomalies, Auto-Blocked IPs, Watched Suspicious IPs (3 equal columns)
                with ui.element("div").classes("w-full grid grid-cols-1 md:grid-cols-3 gap-4 items-stretch"):
                    # 1) Anomalous Responses Card
                    with ui.card().classes(card_cls) as anomaly_card:
                        with ui.column().classes("w-full gap-1"):
                            with ui.row().classes("w-full h-7 items-center justify-between gap-2 no-wrap"):
                                ui.label(t("dashboard.security_anomalies", request=request)).classes(
                                    "text-xs font-medium text-slate-500 whitespace-nowrap"
                                )
                                with ui.element("div").on("click.stop", lambda: None):
                                    (
                                        ui.select(
                                            options=window_options,
                                            value=str(state["anomaly_window_hours"]),
                                            on_change=on_anomaly_window_change,
                                        )
                                        .props("dense borderless options-dense")
                                        .classes("text-xs text-slate-600 min-w-[92px]")
                                        .on("click.stop", lambda: None)
                                    )
                            ui.label(anomaly_value).classes(f"text-2xl font-bold leading-tight {anomaly_color}")
                        with ui.column().classes("w-full gap-0.5 mt-2"):
                            ui.label(anomaly_sub).classes("text-[11px] text-slate-400 leading-snug")
                            pending_fallback = int(getattr(sec, "audit_fallback_pending_count", 0) or 0)
                            if pending_fallback > 0:
                                ui.label(
                                    t(
                                        "dashboard.audit_fallback_pending",
                                        request=request,
                                        count=f"{pending_fallback:,}",
                                    )
                                ).classes("text-[11px] font-semibold text-amber-700 leading-snug")
                        anomaly_card.on("click", lambda h=anomaly_href: ui.navigate.to(h))

                    # 2) Auto-Blocked IPs Card with independent period selector
                    with ui.card().classes(card_cls) as auto_block_card:
                        with ui.column().classes("w-full gap-1"):
                            with ui.row().classes("w-full h-7 items-center justify-between gap-2 no-wrap"):
                                ui.label(t("dashboard.auto_blocked_ips", request=request)).classes(
                                    "text-xs font-medium text-slate-500 whitespace-nowrap"
                                )
                                with ui.element("div").on("click.stop", lambda: None):
                                    (
                                        ui.select(
                                            options=window_options,
                                            value=str(state["auto_block_window_hours"]),
                                            on_change=on_auto_block_window_change,
                                        )
                                        .props("dense borderless options-dense")
                                        .classes("text-xs text-slate-600 min-w-[92px]")
                                        .on("click.stop", lambda: None)
                                    )
                            ui.label(auto_block_value).classes(f"text-2xl font-bold leading-tight {auto_block_color}")
                        with ui.column().classes("w-full gap-0.5 mt-2"):
                            ui.label(auto_block_sub).classes("text-[11px] text-slate-400 leading-snug")
                        auto_block_card.on("click", lambda: ui.navigate.to("/admins/access-control"))

                    # 3) Watched Suspicious IPs Card (aligned header height h-7)
                    with ui.card().classes(card_cls) as suspicious_card:
                        with ui.column().classes("w-full gap-1"):
                            with ui.row().classes("w-full h-7 items-center justify-between gap-2 no-wrap"):
                                ui.label(t("dashboard.suspicious_ips", request=request)).classes(
                                    "text-xs font-medium text-slate-500 whitespace-nowrap"
                                )
                            ui.label(suspicious_value).classes(f"text-2xl font-bold leading-tight {suspicious_color}")
                        with ui.column().classes("w-full gap-0.5 mt-2"):
                            ui.label(suspicious_sub).classes("text-[11px] text-slate-400 leading-snug")
                        suspicious_card.on("click", lambda: ui.navigate.to("/admins/access-control"))

                # Row 2-B: Account Status KPI Cards (3 equal columns)
                acct_grid = ui.element("div").classes("w-full grid grid-cols-1 md:grid-cols-3 gap-4 items-stretch")
                render_kpi_cards(
                    [
                        KpiCardItem(
                            key="locked_users",
                            label_key="dashboard.locked_users",
                            label="잠금 발생 계정",
                            value=f"{sec.locked_users:,}",
                            color="text-rose-600" if sec.locked_users > 0 else "text-slate-900",
                            subtitle=t("dashboard.locked_users_desc", request=request),
                            href="/admins/users?status=inactive",
                        ),
                        KpiCardItem(
                            key="inactive_users",
                            label_key="dashboard.inactive_users",
                            label="비활성 계정",
                            value=f"{sec.inactive_users:,}",
                            color="text-amber-600" if sec.inactive_users > 0 else "text-slate-900",
                            subtitle=t("dashboard.inactive_users_desc", request=request),
                            href="/admins/users?status=inactive",
                        ),
                        KpiCardItem(
                            key="deleted_users",
                            label_key="dashboard.deleted_users",
                            label="탈퇴 계정",
                            value=f"{sec.deleted_users:,}",
                            color="text-rose-600" if sec.deleted_users > 0 else "text-slate-900",
                            subtitle=t("dashboard.deleted_users_desc", request=request),
                            href="/admins/users?status=deleted",
                        ),
                    ],
                    request=request,
                    container=acct_grid,
                )

        async def refresh_system_only() -> None:
            if state["refreshing_system"]:
                return
            state["refreshing_system"] = True
            try:
                sys_overview = await get_system_health_overview()
                render_system_row(sys_overview.system, sys_overview.databases)
            except ServiceError as exc:
                notify_error(exc, request=request)
            except Exception as exc:
                notify_error(exc, request=request)
            finally:
                state["refreshing_system"] = False

        async def refresh_security_only() -> None:
            try:
                sec = await get_security_and_account_summary(
                    window_hours=state["anomaly_window_hours"],
                    auto_block_window_hours=state["auto_block_window_hours"],
                )
            except ServiceError as exc:
                notify_error(exc, request=request)
                return
            except Exception as exc:
                notify_error(exc, request=request)
                return
            render_security_row(sec)

        async def load_overview() -> None:
            try:
                with loading_scope(refresh_btn):
                    overview = await get_admin_dashboard_overview(
                        window_hours=state["anomaly_window_hours"],
                        auto_block_window_hours=state["auto_block_window_hours"],
                    )
            except ServiceError as exc:
                if not state["initial_loaded"]:
                    system_row.clear()
                    security_container.clear()
                notify_error(exc, request=request)
                return
            except Exception as exc:
                if not state["initial_loaded"]:
                    system_row.clear()
                    security_container.clear()
                notify_error(exc, request=request)
                return

            state["initial_loaded"] = True
            render_system_row(overview.system, overview.databases)
            render_security_row(overview.security)

        auto_timer = ui.timer(5.0, refresh_system_only, active=False)

        def on_auto_refresh_change(e) -> None:
            val = str(e.value or "off")
            if val == "off":
                auto_timer.active = False
                return
            auto_timer.interval = float(val)
            auto_timer.active = True

        auto_refresh_select.on_value_change(on_auto_refresh_change)
        refresh_btn.on_click(load_overview)
        render_initial_skeletons()
        ui.timer(0.01, load_overview, once=True)
