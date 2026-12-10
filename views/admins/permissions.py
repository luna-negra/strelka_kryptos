# import modules
from fastapi import Request
from pydantic import ValidationError
from strelka.exceptions import ServiceError
from schemas.rbac import (
    PermissionResponse,
    PermissionUpdateRequest,
)
from services.rbac import (
    delete_permission,
    list_permissions,
    sync_rbac_defaults_and_permissions,
    update_permission,
)
from . import (
    KpiCardItem,
    admin_layout,
    admin_page,
    build_table_columns,
    confirm_dialog,
    get_request_user,
    loading_scope,
    notify_error,
    notify_success,
    render_kpi_cards,
    render_kpi_skeleton,
    t,
    ui,
)


@admin_page("/permissions")
async def admin_permissions_page(request: Request):
    current_admin = get_request_user(request)
    admin_id = current_admin.id if current_admin is not None else ""

    state: dict = {
        "search": "",
        "status_filter": "all",
        "perms_by_id": {},
        "initial_loaded": False,
    }

    with admin_layout(title=t("admin_permissions.title", request=request), request=request):
        with ui.row().classes("w-full items-center justify-between gap-3 flex-wrap"):
            ui.label(t("admin_permissions.heading", request=request)).classes("text-2xl font-bold text-slate-900")
            sync_btn = ui.button(
                t("admin_permissions.sync_btn", request=request),
                icon="sync",
            ).props("outline color=primary no-caps")

        with ui.card().classes("w-full p-4 bg-blue-50/70 border border-blue-200 shadow-none"):
            with ui.row().classes("items-start gap-2 no-wrap"):
                ui.icon("info", size="1.2rem").classes("text-blue-600 mt-0.5")
                ui.label(t("admin_permissions.info_banner", request=request)).classes("text-xs text-blue-900")

        kpi_row = ui.row().classes("w-full gap-4 flex-wrap")
        render_kpi_skeleton(3, show_subtitle=False, container=kpi_row)

        with ui.card().classes("w-full p-4 bg-white border border-slate-200 shadow-sm"):
            with ui.row().classes("w-full items-center gap-3 flex-wrap"):
                search_input = ui.input(t("admin_permissions.search_label", request=request)).props(
                    "outlined dense clearable"
                ).classes("flex-1 min-w-[240px]")
                status_select = ui.select(
                    options={
                        "all": t("admin_permissions.status_all", request=request),
                        "in_code": t("admin_permissions.status_in_code", request=request),
                        "unused": t("admin_permissions.status_unused", request=request),
                    },
                    value="all",
                    label=t("admin_permissions.status_filter", request=request),
                ).props("outlined dense").classes("w-40")
                search_btn = ui.button(t("common.search", request=request), icon="search").props(
                    "color=primary no-caps"
                )

        columns = [
            *build_table_columns(
                PermissionResponse,
                include=[
                    "code",
                    "description",
                    "status",
                    "role_count",
                    "user_count",
                    "updated_at",
                ],
                align_map={
                    "status": "center",
                    "role_count": "center",
                    "user_count": "center",
                },
                field_overrides={
                    "status": "status_text",
                    "updated_at": "updated_at_text",
                },
                request=request,
            ),
            {
                "name": "actions",
                "label": t("fields.actions", request=request),
                "field": "actions",
                "align": "center",
                "sortable": False,
            },
        ]

        edit_btn_label = t("admin_permissions.edit_desc_btn", request=request)
        delete_btn_label = t("admin_permissions.delete_btn", request=request)

        with ui.card().classes("w-full p-4 bg-white border border-slate-200 shadow-sm"):
            total_label = ui.label("").classes("text-xs text-slate-500 mb-2")
            table = ui.table(
                columns=columns,
                rows=[],
                row_key="id",
            ).classes("w-full cursor-pointer")

            table.add_slot(
                "body-cell-status",
                """
                <q-td :props="props">
                    <q-badge
                        :color="props.row.badge_color"
                        :label="props.row.status_text"
                        class="px-2 py-0.5 text-xs"
                    />
                </q-td>
                """,
            )
            table.add_slot(
                "body-cell-actions",
                f"""
                <q-td :props="props" @click.stop>
                    <div class="row items-center justify-center q-gutter-xs no-wrap">
                        <q-btn
                            flat
                            dense
                            size="sm"
                            color="primary"
                            label="{edit_btn_label}"
                            @click="$parent.$emit('edit_perm', props.row.id)"
                        />
                        <q-btn
                            flat
                            dense
                            size="sm"
                            color="negative"
                            label="{delete_btn_label}"
                            :disable="props.row.is_system || props.row.is_in_code"
                            @click="$parent.$emit('delete_perm', props.row.id)"
                        />
                    </div>
                </q-td>
                """,
            )

        async def apply_kpi_filter(selected_card: KpiCardItem) -> None:
            patch = dict(selected_card.filter_patch or {})
            target_status = str(patch.get("status_filter") or "all")
            state["status_filter"] = target_status
            status_select.value = target_status
            await load_permissions()

        async def load_permissions() -> None:
            state["search"] = (search_input.value or "").strip()
            state["status_filter"] = str(status_select.value or "all")
            in_code_only = None
            if state["status_filter"] == "in_code":
                in_code_only = True
            elif state["status_filter"] == "unused":
                in_code_only = False

            try:
                with loading_scope(table, search_btn):
                    all_res = await list_permissions()
                    filtered_res = (
                        all_res
                        if not state["search"] and in_code_only is None
                        else await list_permissions(search=state["search"] or None, in_code_only=in_code_only)
                    )
            except ServiceError as exc:
                if not state["initial_loaded"]:
                    kpi_row.clear()
                notify_error(exc, request=request)
                return

            state["initial_loaded"] = True

            in_code_count = sum(1 for item in all_res.items if item.is_in_code)
            unused_count = sum(1 for item in all_res.items if not item.is_in_code and not item.is_system)

            render_kpi_cards(
                [
                    KpiCardItem(
                        key="total_perms",
                        label_key="admin_permissions.kpi_total",
                        label="전체 등록 권한",
                        value=f"{all_res.total:,}",
                        color="text-slate-900",
                        filter_patch={"status_filter": "all"},
                        active=(state["status_filter"] == "all"),
                    ),
                    KpiCardItem(
                        key="in_code_perms",
                        label_key="admin_permissions.kpi_in_code",
                        label="코드 연동 권한",
                        value=f"{in_code_count:,}",
                        color="text-emerald-700",
                        filter_patch={"status_filter": "in_code"},
                        active=(state["status_filter"] == "in_code"),
                    ),
                    KpiCardItem(
                        key="unused_perms",
                        label_key="admin_permissions.kpi_unused",
                        label="미사용 (정리 가능)",
                        value=f"{unused_count:,}",
                        color="text-amber-700" if unused_count > 0 else "text-slate-900",
                        filter_patch={"status_filter": "unused"},
                        active=(state["status_filter"] == "unused"),
                    ),
                ],
                on_select=apply_kpi_filter,
                request=request,
                container=kpi_row,
            )

            state["perms_by_id"] = {item.id: item for item in filtered_res.items}
            badge_system_lbl = t("admin_permissions.badge_system", request=request)
            badge_in_code_lbl = t("admin_permissions.badge_in_code", request=request)
            badge_unused_lbl = t("admin_permissions.badge_unused", request=request)

            rows = []
            for item in filtered_res.items:
                if item.is_system:
                    status_text = badge_system_lbl
                    badge_color = "indigo-7"
                elif item.is_in_code:
                    status_text = badge_in_code_lbl
                    badge_color = "positive"
                else:
                    status_text = badge_unused_lbl
                    badge_color = "warning"
                rows.append(
                    {
                        "id": item.id,
                        "code": item.code,
                        "description": item.description or "-",
                        "status_text": status_text,
                        "badge_color": badge_color,
                        "is_in_code": item.is_in_code,
                        "is_system": item.is_system,
                        "role_count": item.role_count,
                        "user_count": item.user_count,
                        "updated_at_text": item.updated_at.strftime("%Y-%m-%d %H:%M"),
                    }
                )

            table.rows = rows
            table.update()
            total_label.text = t("admin_permissions.total_summary", request=request, total=filtered_res.total)

        async def open_edit_description_dialog(perm_item: PermissionResponse | None) -> None:
            if perm_item is None:
                return

            with ui.dialog() as dialog, ui.card().classes("w-full max-w-md p-6"):
                with ui.row().classes("w-full items-center justify-between mb-3"):
                    ui.label(t("admin_permissions.edit_dialog_title", request=request)).classes(
                        "text-lg font-bold text-slate-900"
                    )
                    ui.button(icon="close", on_click=dialog.close).props("flat round dense color=grey-7")

                ui.label(perm_item.code).classes("text-sm font-mono font-semibold text-slate-800 mb-3")
                desc_input = ui.input(
                    t("admin_permissions.desc_input", request=request),
                    value=perm_item.description,
                ).props("outlined dense").classes("w-full")

                async def handle_save() -> None:
                    try:
                        payload = PermissionUpdateRequest(description=(desc_input.value or "").strip())
                        await update_permission(perm_item.id, payload, admin_id=admin_id)
                    except (ValidationError, ServiceError) as exc:
                        notify_error(exc, request=request)
                        return

                    notify_success(t("admin_permissions.desc_saved_msg", request=request))
                    dialog.close()
                    await load_permissions()

                desc_input.on("keydown.enter", handle_save)

                with ui.row().classes("w-full justify-end gap-2 mt-5"):
                    ui.button(t("common.cancel", request=request), on_click=dialog.close).props(
                        "flat color=grey-7 no-caps"
                    )
                    ui.button(t("common.save", request=request), on_click=handle_save).props(
                        "color=primary no-caps"
                    )

            dialog.open()

        async def handle_delete_permission(perm_id: str | None) -> None:
            perm_item = state["perms_by_id"].get(str(perm_id or ""))
            if perm_item is None or perm_item.is_system or perm_item.is_in_code:
                return

            confirmed = await confirm_dialog(
                t("admin_permissions.delete_confirm_title", request=request),
                t(
                    "admin_permissions.delete_confirm_msg",
                    request=request,
                    code=perm_item.code,
                    role_count=perm_item.role_count,
                    user_count=perm_item.user_count,
                ),
                confirm_label=t("admin_permissions.delete_btn", request=request),
                cancel_label=t("common.cancel", request=request),
                confirm_color="negative",
            )
            if not confirmed:
                return

            try:
                res = await delete_permission(perm_item.id, admin_id=admin_id)
            except ServiceError as exc:
                notify_error(exc, request=request)
                return

            notify_success(
                t(
                    "admin_permissions.deleted_msg",
                    request=request,
                    code=res.deleted_code,
                    role_count=res.affected_roles_count,
                    user_count=res.affected_users_count,
                )
            )
            await load_permissions()

        async def handle_sync() -> None:
            try:
                with loading_scope(sync_btn):
                    res = await sync_rbac_defaults_and_permissions(admin_id=admin_id)
            except ServiceError as exc:
                notify_error(exc, request=request)
                return
            notify_success(
                t(
                    "admin_permissions.sync_done_msg",
                    request=request,
                    total=res.total,
                    added=res.added_count,
                    restored=res.marked_in_code_count,
                    unused=res.marked_unused_count,
                )
            )
            await load_permissions()

        async def handle_edit_event(e) -> None:
            await open_edit_description_dialog(state["perms_by_id"].get(str(e.args or "")))

        async def handle_delete_event(e) -> None:
            await handle_delete_permission(str(e.args or ""))

        async def handle_row_click(e) -> None:
            if isinstance(e.args, list) and len(e.args) > 1 and isinstance(e.args[1], dict):
                perm_id = e.args[1].get("id")
                await open_edit_description_dialog(state["perms_by_id"].get(str(perm_id or "")))

        async def handle_status_filter_change(e) -> None:
            if str(e.value or "all") != state["status_filter"]:
                await load_permissions()

        sync_btn.on_click(handle_sync)
        search_btn.on_click(load_permissions)
        search_input.on("keydown.enter", load_permissions)
        status_select.on_value_change(handle_status_filter_change)
        table.on("edit_perm", handle_edit_event)
        table.on("delete_perm", handle_delete_event)
        table.on("rowClick", handle_row_click)

        ui.timer(0.01, load_permissions, once=True)
