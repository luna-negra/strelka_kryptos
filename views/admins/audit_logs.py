# import modules
import json

from fastapi import Request
from strelka.exceptions import ServiceError
from strelka.middlewares.access_control import (
    block_ip_address,
    resolve_client_ip,
    validate_ip_address,
)
from strelka.views import extract_error_message
from schemas.audit_logs import AuditLogResponse
from services.audit_logs import (
    DEFAULT_AUDIT_KPI_DEFINITIONS,
    get_audit_db_status,
    list_audit_logs,
    reconnect_and_migrate_audit_logs,
    reconnect_audit_db,
)
from . import (
    KpiCardItem,
    admin_layout,
    admin_page,
    build_table_columns,
    get_request_user,
    notify_error,
    notify_success,
    notify_warning,
    render_kpi_cards,
    t,
    ui,
)

# Customize or extend Audit Log KPI cards for this project.
# Ready-made presets: DEFAULT_AUDIT_KPI_DEFINITIONS, SECURITY_AUDIT_KPI_PRESET, PERFORMANCE_AUDIT_KPI_PRESET
# See services.audit_logs.AuditKpiDefinition for adding custom MongoDB queries/evaluators.
AUDIT_KPI_DEFINITIONS = list(DEFAULT_AUDIT_KPI_DEFINITIONS)


def _parse_status_codes(raw: str | None) -> list[int]:
    if not raw or not raw.strip():
        return []
    codes: list[int] = []
    for token in raw.split(","):
        stripped = token.strip()
        if not stripped:
            continue
        if not stripped.isdigit():
            raise ValueError(f"Invalid status code: {stripped}")
        code_int = int(stripped)
        if code_int < 100 or code_int > 599:
            raise ValueError(f"Status code out of HTTP range (100-599): {code_int}")
        if code_int not in codes:
            codes.append(code_int)
    return codes


@admin_page("/audit-logs")
async def admin_audit_logs_page(
    request: Request,
    status_group: str = "all",
    hours: int | None = None,
    status_codes: str = "",
):
    initial_status_group = (
        status_group if status_group in ("all", "2xx", "3xx", "4xx", "5xx", "errors") else "all"
    )
    initial_window_hours = int(hours) if hours is not None and int(hours) > 0 else None
    try:
        initial_status_codes = _parse_status_codes(status_codes)
        initial_codes_text = ", ".join(str(code) for code in initial_status_codes)
    except ValueError:
        initial_status_codes = []
        initial_codes_text = ""

    state = {
        "search": "",
        "method": "ALL",
        "status_group": initial_status_group,
        "status_codes": initial_status_codes,
        "window_hours": initial_window_hours,
        "min_exec_time": None,
        "offset": 0,
        "limit": 20,
        "total": 0,
        "rows_by_id": {},
    }

    with admin_layout(title=t("admin_audit.title", request=request), request=request):
        ui.label(t("admin_audit.heading", request=request)).classes("text-2xl font-bold text-slate-900")

        # Optional notice banner shown when MongoDB 'audit' connection is unavailable
        unavailable_card = ui.card().classes("w-full p-5 bg-amber-50 border border-amber-300 shadow-sm")
        unavailable_card.visible = False
        with unavailable_card:
            with ui.row().classes("w-full items-center justify-between gap-4 flex-wrap"):
                with ui.column().classes("gap-1 flex-1 min-w-[240px]"):
                    unavailable_title = ui.label(t("admin_audit.unavailable_title", request=request)).classes(
                        "text-base font-semibold text-amber-800"
                    )
                    unavailable_desc = ui.label("").classes("text-sm text-amber-700")
                reconnect_btn = ui.button(
                    t("admin_audit.reconnect_btn", request=request),
                    icon="sync",
                ).props("outline color=warning no-caps")

        # Fallback spool notice shown when pending local audit logs exist after DB outage
        fallback_card = ui.card().classes("w-full p-5 bg-orange-50 border border-orange-300 shadow-sm")
        fallback_card.visible = False
        with fallback_card:
            with ui.row().classes("w-full items-center justify-between gap-4 flex-wrap"):
                with ui.column().classes("gap-1 flex-1 min-w-[240px]"):
                    fallback_title = ui.label("").classes("text-base font-semibold text-orange-900")
                    fallback_desc = ui.label("").classes("text-sm text-orange-800")
                    fallback_cap_warn = ui.label("").classes("text-xs font-semibold text-rose-700")
                    fallback_cap_warn.visible = False
                migrate_btn = ui.button(
                    t("admin_audit.migrate_btn", request=request),
                    icon="cloud_upload",
                ).props("color=warning no-caps")

        # Extensible KPI Cards (driven by AUDIT_KPI_DEFINITIONS)
        kpi_row = ui.row().classes("w-full gap-4 flex-wrap")

        # Search & Filter Bar
        with ui.card().classes("w-full p-4 bg-white border border-slate-200 shadow-sm"):
            with ui.row().classes("w-full items-center gap-3 flex-wrap"):
                search_input = ui.input(t("admin_audit.search_label", request=request)).props(
                    "outlined dense clearable"
                ).classes("flex-1 min-w-[240px]")
                method_select = ui.select(
                    options={
                        "ALL": t("admin_audit.method_all", request=request),
                        "GET": "GET",
                        "POST": "POST",
                        "PUT": "PUT",
                        "PATCH": "PATCH",
                        "DELETE": "DELETE",
                    },
                    value="ALL",
                    label=t("fields.method", request=request),
                ).props("outlined dense").classes("w-32")
                status_select = ui.select(
                    options={
                        "all": t("admin_audit.status_all", request=request),
                        "2xx": t("admin_audit.status_2xx", request=request),
                        "3xx": t("admin_audit.status_3xx", request=request),
                        "4xx": t("admin_audit.status_4xx", request=request),
                        "5xx": t("admin_audit.status_5xx", request=request),
                        "errors": t("admin_audit.status_errors", request=request),
                    },
                    value=initial_status_group,
                    label=t("fields.status_code", request=request),
                ).props("outlined dense").classes("w-40")
                status_codes_input = ui.input(
                    label=t("admin_audit.status_codes_label", request=request),
                    placeholder=t("admin_audit.status_codes_placeholder", request=request),
                    value=initial_codes_text,
                ).props("outlined dense clearable").classes("w-44")

                window_options: dict[str, str] = {
                    "all": t("admin_audit.window_all", request=request),
                    "1": t("admin_audit.window_1h", request=request),
                    "6": t("admin_audit.window_6h", request=request),
                    "24": t("admin_audit.window_24h", request=request),
                    "168": t("admin_audit.window_7d", request=request),
                }
                initial_window_val = (
                    str(initial_window_hours) if initial_window_hours is not None else "all"
                )
                if initial_window_val != "all" and initial_window_val not in window_options:
                    window_options[initial_window_val] = t(
                        "admin_audit.window_custom",
                        request=request,
                        hours=initial_window_hours,
                    )
                window_select = ui.select(
                    options=window_options,
                    value=initial_window_val,
                    label=t("admin_audit.window_label", request=request),
                ).props("outlined dense").classes("w-36")

                latency_select = ui.select(
                    options={
                        "all": t("admin_audit.latency_all", request=request),
                        "slow": t("admin_audit.latency_slow", request=request),
                    },
                    value="all",
                    label=t("admin_audit.slow_filter_label", request=request),
                ).props("outlined dense").classes("w-44")

                search_btn = ui.button(t("common.search", request=request), icon="search").props(
                    "color=primary no-caps"
                )
                reset_btn = ui.button(t("admin_audit.reset_btn", request=request), icon="refresh").props(
                    "outline color=grey-7 no-caps"
                )

        columns = build_table_columns(
            AuditLogResponse,
            include=[
                "created_at",
                "method",
                "path",
                "status_code",
                "exec_time",
                "accessor",
                "client_ip",
                "request_id",
            ],
            align_map={
                "method": "center",
                "status_code": "center",
                "exec_time": "right",
            },
            field_overrides={
                "created_at": "created_at_text",
                "exec_time": "exec_time_text",
            },
            request=request,
        )

        with ui.card().classes("w-full p-4 bg-white border border-slate-200 shadow-sm"):
            total_label = ui.label("").classes("text-xs text-slate-500 mb-2")
            table = ui.table(
                columns=columns,
                rows=[],
                row_key="id",
            ).classes("w-full cursor-pointer")

            table.add_slot(
                "body-cell-status_code",
                """
                <q-td :props="props">
                    <q-badge
                        :color="props.value >= 500 ? 'negative' : (props.value >= 400 ? 'warning' : 'positive')"
                        :label="String(props.value)"
                    />
                </q-td>
                """,
            )

            with ui.row().classes("w-full justify-between items-center mt-3"):
                page_label = ui.label("").classes("text-xs text-slate-500")
                with ui.row().classes("gap-2"):
                    prev_btn = ui.button(t("admin_users.prev", request=request), icon="chevron_left").props(
                        "outline dense no-caps color=grey-7"
                    )
                    next_btn = ui.button(t("admin_users.next", request=request), icon="chevron_right").props(
                        "outline dense no-caps color=grey-7"
                    )

        def open_detail_dialog(row: dict) -> None:
            raw_item = state["rows_by_id"].get(row.get("id"))
            if not raw_item:
                return

            with ui.dialog() as dialog, ui.card().classes("w-full max-w-2xl p-6"):
                with ui.row().classes("w-full items-center justify-between mb-3"):
                    ui.label(t("admin_audit.detail_title", request=request)).classes(
                        "text-lg font-bold text-slate-900"
                    )
                    ui.button(icon="close", on_click=dialog.close).props("flat round dense color=grey-7")

                with ui.column().classes("w-full gap-2 text-sm text-slate-700"):
                    ui.label(f"{t('fields.request_id', request=request)}: {raw_item.request_id}")
                    ui.label(f"{t('fields.created_at', request=request)}: {raw_item.created_at.strftime('%Y-%m-%d %H:%M:%S')}")
                    ui.label(
                        f"{t('fields.method', request=request)} / {t('fields.path', request=request)}: "
                        f"{raw_item.method} {raw_item.path}"
                    )
                    ui.label(
                        f"{t('fields.status_code', request=request)} / {t('fields.exec_time', request=request)}: "
                        f"{raw_item.status_code} ({raw_item.exec_time:.2f} ms)"
                    )
                    ui.label(
                        f"{t('fields.accessor', request=request)}: {raw_item.accessor} "
                        f"({raw_item.accessor_id or '-'}) / {raw_item.client_ip}"
                    )
                    ui.label(f"{t('fields.user_agent', request=request)}: {raw_item.user_agent or '-'}").classes(
                        "break-all text-xs text-slate-500"
                    )

                ui.separator().classes("my-3")
                for section_label, data in (
                    ("Path Params", raw_item.path_params),
                    ("Query Params", raw_item.query_params),
                    (t("fields.payload", request=request), raw_item.payload),
                ):
                    ui.label(section_label).classes("text-xs font-semibold text-slate-600 mt-2")
                    pretty = json.dumps(data, ensure_ascii=False, indent=2, default=str)
                    ui.code(pretty, language="json").classes("w-full max-h-48 overflow-auto text-xs")

                current_admin = get_request_user(request)
                admin_perms = set(getattr(current_admin, "permissions", []) or [])
                can_block_ip = (
                    current_admin is None
                    or "*" in admin_perms
                    or "admin.access_control.manage" in admin_perms
                )
                actor_label = str(
                    getattr(current_admin, "identity", None)
                    or getattr(current_admin, "display_name", None)
                    or "admin"
                )
                target_ip = str(raw_item.client_ip or "").strip()
                try:
                    normalized_target_ip = validate_ip_address(target_ip)
                except ServiceError:
                    normalized_target_ip = None

                def open_quick_block_dialog() -> None:
                    if not normalized_target_ip:
                        return
                    default_reason = (
                        f"Audit log block: {raw_item.method} {raw_item.path} ({raw_item.status_code})"
                    )[:255]
                    with ui.dialog() as block_dlg, ui.card().classes("w-full max-w-md p-6"):
                        ui.label(
                            t("admin_audit.block_ip_dialog_title", request=request, ip=normalized_target_ip)
                        ).classes("text-lg font-bold text-slate-900 mb-3")

                        dur_select = ui.select(
                            options={
                                "900": t("admin_access_control.dur_15m", request=request),
                                "3600": t("admin_access_control.dur_1h", request=request),
                                "21600": t("admin_access_control.dur_6h", request=request),
                                "86400": t("admin_access_control.dur_24h", request=request),
                            },
                            value="900",
                            label=t("admin_access_control.manual_duration_label", request=request),
                        ).props("outlined dense").classes("w-full mb-3")
                        reason_input = ui.input(
                            label=t("admin_access_control.manual_reason_label", request=request),
                            value=default_reason,
                        ).props("outlined dense").classes("w-full mb-4")

                        async def confirm_block() -> None:
                            submit_btn.disable()
                            try:
                                await block_ip_address(
                                    ip=normalized_target_ip,
                                    duration_seconds=int(dur_select.value or "900"),
                                    reason=str(reason_input.value or "").strip() or default_reason,
                                    source="manual",
                                    created_by=actor_label,
                                    self_ip=resolve_client_ip(request),
                                )
                            except ServiceError as exc:
                                notify_error(exc, request=request)
                                return
                            except Exception as exc:
                                notify_error(exc, request=request)
                                return
                            finally:
                                submit_btn.enable()

                            notify_success(
                                t("admin_access_control.blocked_msg", request=request, ip=normalized_target_ip)
                            )
                            block_dlg.close()

                        with ui.row().classes("w-full justify-end gap-2"):
                            ui.button(t("common.cancel", request=request), on_click=block_dlg.close).props(
                                "flat color=grey-7 no-caps"
                            )
                            submit_btn = ui.button(
                                t("admin_audit.block_ip_confirm_btn", request=request),
                                icon="block",
                                on_click=confirm_block,
                            ).props("color=negative no-caps")

                    block_dlg.open()

                with ui.row().classes("w-full justify-between items-center mt-4"):
                    if can_block_ip and normalized_target_ip:
                        ui.button(
                            t("admin_audit.block_ip_btn", request=request),
                            icon="block",
                            on_click=open_quick_block_dialog,
                        ).props("outline color=negative no-caps")
                    else:
                        ui.element("div")
                    ui.button(t("common.close", request=request), on_click=dialog.close).props(
                        "color=primary no-caps"
                    )

            dialog.open()

        def _is_kpi_active(kpi) -> bool:
            patch = kpi.filter_patch or {}
            if not patch:
                return False
            if state["status_codes"] and "status_group" in patch:
                return False
            if "min_exec_time" in patch and patch["min_exec_time"] is not None:
                if state["min_exec_time"] != patch["min_exec_time"]:
                    return False
                if "status_group" in patch:
                    return state["status_group"] == patch["status_group"]
                return True
            if "status_group" in patch:
                if patch["status_group"] == "all":
                    return state["status_group"] == "all" and state["min_exec_time"] is None
                return state["status_group"] == patch["status_group"] and state["min_exec_time"] is None
            return False

        async def _apply_kpi_filter(selected_card: KpiCardItem) -> None:
            patch = dict(selected_card.filter_patch or {})
            if "status_group" in patch:
                state["status_codes"] = []
                status_codes_input.value = ""
                state["status_group"] = patch["status_group"]
                status_select.value = patch["status_group"]
            if "method" in patch:
                state["method"] = patch["method"]
                method_select.value = patch["method"]
            if "min_exec_time" in patch:
                state["min_exec_time"] = patch["min_exec_time"]
                latency_select.value = "slow" if patch["min_exec_time"] else "all"
            state["offset"] = 0
            await load_logs()

        def render_kpis(kpis: list) -> None:
            items = [
                KpiCardItem(
                    key=kpi.key,
                    label_key=kpi.label_key,
                    label=kpi.label,
                    value=kpi.value,
                    color=kpi.color,
                    subtitle=getattr(kpi, "subtitle", None),
                    filter_patch=kpi.filter_patch,
                    active=_is_kpi_active(kpi),
                )
                for kpi in kpis
            ]
            render_kpi_cards(items, on_select=_apply_kpi_filter, request=request, container=kpi_row)

        def refresh_fallback_banner() -> None:
            status = get_audit_db_status()
            reconnect_btn.visible = bool(status.get("configured"))
            pending_count = int(status.get("pending_count") or 0)
            if pending_count <= 0:
                fallback_card.visible = False
                fallback_cap_warn.visible = False
                return

            pending_kb = max(1, (int(status.get("pending_bytes") or 0) + 1023) // 1024)
            max_bytes = int(status.get("max_bytes") or 0)
            max_mb_text = f"{max(1, max_bytes // (1024 * 1024))} MB" if max_bytes > 0 else "∞"
            fallback_title.text = t(
                "admin_audit.fallback_banner_title",
                request=request,
                count=pending_count,
            )
            fallback_desc.text = t(
                "admin_audit.fallback_banner_desc",
                request=request,
                count=pending_count,
                size_kb=pending_kb,
                max_mb=max_mb_text,
                path=status.get("fallback_path") or "",
            )
            if status.get("size_limit_reached"):
                fallback_cap_warn.text = t("admin_audit.fallback_cap_reached", request=request)
                fallback_cap_warn.visible = True
            else:
                fallback_cap_warn.visible = False
            fallback_card.visible = True

        async def load_logs() -> None:
            refresh_fallback_banner()
            try:
                res = await list_audit_logs(
                    search=state["search"] or None,
                    method=state["method"] or None,
                    status_group=state["status_group"] or None,
                    status_codes=state["status_codes"] or None,
                    window_hours=state["window_hours"],
                    min_exec_time=state["min_exec_time"],
                    limit=state["limit"],
                    offset=state["offset"],
                    include_kpis=True,
                    kpi_definitions=AUDIT_KPI_DEFINITIONS,
                )
            except ServiceError as exc:
                refresh_fallback_banner()
                if exc.code in ("AUDIT_DB_NOT_CONFIGURED", "DATABASE_TIMEOUT", "DATABASE_UNAVAILABLE"):
                    unavailable_desc.text = extract_error_message(exc, request=request)
                    unavailable_card.visible = True
                    table.rows = []
                    table.update()
                    kpi_row.clear()
                    total_label.text = ""
                    page_label.text = ""
                    prev_btn.set_enabled(False)
                    next_btn.set_enabled(False)
                    if exc.code in ("DATABASE_TIMEOUT", "DATABASE_UNAVAILABLE"):
                        notify_error(exc, request=request)
                    return
                notify_error(exc, request=request)
                return
            except Exception as exc:
                refresh_fallback_banner()
                unavailable_desc.text = extract_error_message(exc, request=request)
                unavailable_card.visible = True
                notify_error(exc, request=request)
                return

            unavailable_card.visible = False
            state["total"] = res.total
            state["rows_by_id"] = {item.id: item for item in res.items}
            render_kpis(res.kpis)

            rows = []
            for item in res.items:
                rows.append(
                    {
                        "id": item.id,
                        "created_at_text": item.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                        "method": item.method,
                        "path": item.path,
                        "status_code": item.status_code,
                        "exec_time_text": f"{item.exec_time:.1f} ms",
                        "accessor": item.accessor,
                        "client_ip": item.client_ip,
                        "request_id": item.request_id,
                    }
                )

            table.rows = rows
            table.update()

            total_pages = max(1, (res.total + state["limit"] - 1) // state["limit"])
            current_page = (state["offset"] // state["limit"]) + 1
            total_label.text = t("admin_audit.total_summary", request=request, total=res.total)
            page_label.text = t(
                "admin_users.page_summary",
                request=request,
                current=current_page,
                total_pages=total_pages,
            )
            prev_btn.set_enabled(state["offset"] > 0)
            next_btn.set_enabled(state["offset"] + state["limit"] < res.total)

        async def apply_filters():
            try:
                parsed_codes = _parse_status_codes(status_codes_input.value)
            except ValueError:
                notify_warning(t("admin_audit.status_codes_invalid", request=request), request=request)
                return

            state["search"] = (search_input.value or "").strip()
            state["method"] = method_select.value or "ALL"
            state["status_group"] = status_select.value or "all"
            state["status_codes"] = parsed_codes
            win_val = str(window_select.value or "all")
            state["window_hours"] = int(win_val) if win_val != "all" else None
            state["min_exec_time"] = 1000.0 if latency_select.value == "slow" else None
            state["offset"] = 0
            await load_logs()

        async def reset_filters():
            search_input.value = ""
            method_select.value = "ALL"
            status_select.value = "all"
            status_codes_input.value = ""
            window_select.value = "all"
            latency_select.value = "all"
            state["search"] = ""
            state["method"] = "ALL"
            state["status_group"] = "all"
            state["status_codes"] = []
            state["window_hours"] = None
            state["min_exec_time"] = None
            state["offset"] = 0
            await load_logs()

        async def go_prev():
            state["offset"] = max(0, state["offset"] - state["limit"])
            await load_logs()

        async def go_next():
            if state["offset"] + state["limit"] < state["total"]:
                state["offset"] += state["limit"]
                await load_logs()

        def handle_row_click(e):
            args = e.args if isinstance(e.args, (list, tuple)) else []
            if len(args) >= 2 and isinstance(args[1], dict):
                open_detail_dialog(args[1])

        async def handle_reconnect():
            reconnect_btn.disable()
            try:
                await reconnect_audit_db()
            except ServiceError as exc:
                notify_error(exc, request=request)
                return
            except Exception as exc:
                notify_error(exc, fallback=t("common.error_generic", request=request), request=request)
                return
            finally:
                reconnect_btn.enable()

            notify_success(t("admin_audit.reconnect_done", request=request))
            await load_logs()

        async def handle_migrate():
            migrate_btn.disable()
            try:
                result = await reconnect_and_migrate_audit_logs()
            except ServiceError as exc:
                notify_error(exc, request=request)
                refresh_fallback_banner()
                return
            except Exception as exc:
                notify_error(exc, fallback=t("common.error_generic", request=request), request=request)
                refresh_fallback_banner()
                return
            finally:
                migrate_btn.enable()

            notify_success(
                t(
                    "admin_audit.migrate_done",
                    request=request,
                    migrated=result.get("migrated", 0),
                    skipped=result.get("skipped_duplicates", 0),
                )
            )
            await load_logs()

        reconnect_btn.on("click", handle_reconnect)
        migrate_btn.on("click", handle_migrate)
        search_btn.on("click", apply_filters)
        reset_btn.on("click", reset_filters)
        search_input.on("keydown.enter", apply_filters)
        status_codes_input.on("keydown.enter", apply_filters)
        prev_btn.on("click", go_prev)
        next_btn.on("click", go_next)
        table.on("rowClick", handle_row_click)

        ui.timer(0.01, load_logs, once=True)
