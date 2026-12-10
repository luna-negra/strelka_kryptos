# import modules
from fastapi import Request
from pydantic import ValidationError
from strelka.exceptions import ServiceError
from schemas.rbac import (
    RoleCreateRequest,
    RoleResponse,
    RoleUpdateRequest,
)
from services.rbac import (
    create_role,
    delete_role,
    list_permissions,
    list_roles,
    update_role,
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


@admin_page("/roles")
async def admin_roles_page(request: Request):
    current_admin = get_request_user(request)
    admin_id = current_admin.id if current_admin is not None else ""

    state: dict = {
        "search": "",
        "roles_by_id": {},
        "initial_loaded": False,
    }

    with admin_layout(title=t("admin_roles.title", request=request), request=request):
        with ui.row().classes("w-full items-center justify-between gap-3 flex-wrap"):
            ui.label(t("admin_roles.heading", request=request)).classes("text-2xl font-bold text-slate-900")
            add_btn = ui.button(
                t("admin_roles.add_btn", request=request),
                icon="add",
            ).props("color=primary no-caps")

        kpi_row = ui.row().classes("w-full gap-4 flex-wrap")
        render_kpi_skeleton(3, show_subtitle=False, container=kpi_row)

        with ui.card().classes("w-full p-4 bg-white border border-slate-200 shadow-sm"):
            with ui.row().classes("w-full items-center gap-3 flex-wrap"):
                search_input = ui.input(t("admin_roles.search_label", request=request)).props(
                    "outlined dense clearable"
                ).classes("flex-1 min-w-[240px]")
                search_btn = ui.button(t("common.search", request=request), icon="search").props(
                    "color=primary no-caps"
                )

        columns = [
            *build_table_columns(
                RoleResponse,
                include=[
                    "name",
                    "description",
                    "default_permissions",
                    "user_count",
                    "is_system",
                    "updated_at",
                ],
                align_map={
                    "user_count": "center",
                    "is_system": "center",
                },
                field_overrides={
                    "default_permissions": "default_permissions_text",
                    "user_count": "user_count_text",
                    "is_system": "type_text",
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

        edit_btn_label = t("admin_roles.edit_btn", request=request)
        delete_btn_label = t("admin_roles.delete_btn", request=request)

        with ui.card().classes("w-full p-4 bg-white border border-slate-200 shadow-sm"):
            total_label = ui.label("").classes("text-xs text-slate-500 mb-2")
            table = ui.table(
                columns=columns,
                rows=[],
                row_key="id",
            ).classes("w-full cursor-pointer")

            table.add_slot(
                "body-cell-is_system",
                """
                <q-td :props="props">
                    <q-badge
                        :color="props.row.is_system ? 'indigo-7' : 'teal-7'"
                        :label="props.row.type_text"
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
                            @click="$parent.$emit('edit_role', props.row.id)"
                        />
                        <q-btn
                            flat
                            dense
                            size="sm"
                            color="negative"
                            label="{delete_btn_label}"
                            :disable="props.row.is_system"
                            @click="$parent.$emit('delete_role', props.row.id)"
                        />
                    </div>
                </q-td>
                """,
            )

        async def load_roles() -> None:
            state["search"] = (search_input.value or "").strip()
            try:
                with loading_scope(table, search_btn):
                    res = await list_roles(search=state["search"] or None)
            except ServiceError as exc:
                if not state["initial_loaded"]:
                    kpi_row.clear()
                notify_error(exc, request=request)
                return

            state["initial_loaded"] = True

            state["roles_by_id"] = {item.id: item for item in res.items}
            custom_count = sum(1 for item in res.items if not item.is_system)
            assigned_users = sum(item.user_count for item in res.items)

            render_kpi_cards(
                [
                    KpiCardItem(
                        key="total_roles",
                        label_key="admin_roles.kpi_total",
                        label="전체 역할",
                        value=f"{res.total:,}",
                        color="text-slate-900",
                    ),
                    KpiCardItem(
                        key="custom_roles",
                        label_key="admin_roles.kpi_custom",
                        label="사용자 정의 역할",
                        value=f"{custom_count:,}",
                        color="text-teal-700",
                    ),
                    KpiCardItem(
                        key="assigned_users",
                        label_key="admin_roles.kpi_assigned_users",
                        label="역할 할당 회원",
                        value=f"{assigned_users:,}",
                        color="text-indigo-700",
                    ),
                ],
                request=request,
                container=kpi_row,
            )

            type_system_lbl = t("admin_roles.type_system", request=request)
            type_custom_lbl = t("admin_roles.type_custom", request=request)
            table.rows = [
                {
                    "id": item.id,
                    "name": item.name,
                    "description": item.description or "-",
                    "default_permissions_text": ", ".join(item.default_permissions) if item.default_permissions else "-",
                    "user_count": item.user_count,
                    "user_count_text": t("admin_roles.user_count_fmt", request=request, count=item.user_count),
                    "is_system": item.is_system,
                    "type_text": type_system_lbl if item.is_system else type_custom_lbl,
                    "updated_at_text": item.updated_at.strftime("%Y-%m-%d %H:%M"),
                }
                for item in res.items
            ]
            table.update()
            total_label.text = t("admin_roles.total_summary", request=request, total=res.total)

        async def open_role_dialog(role_item: RoleResponse | None = None) -> None:
            try:
                perms_res = await list_permissions()
            except ServiceError as exc:
                notify_error(exc, request=request)
                return

            is_edit = role_item is not None
            perm_options: dict[str, str] = {
                perm.code: f"{perm.code} — {perm.description}" if perm.description else perm.code
                for perm in perms_res.items
            }
            if role_item is not None:
                for code in role_item.default_permissions:
                    if code and code not in perm_options:
                        perm_options[code] = code

            dialog_title = (
                t("admin_roles.dialog_edit_title", request=request, name=role_item.name)
                if role_item is not None
                else t("admin_roles.dialog_create_title", request=request)
            )

            with ui.dialog() as dialog, ui.card().classes("w-full max-w-xl p-6"):
                with ui.row().classes("w-full items-center justify-between mb-3"):
                    ui.label(dialog_title).classes("text-lg font-bold text-slate-900")
                    ui.button(icon="close", on_click=dialog.close).props("flat round dense color=grey-7")

                with ui.column().classes("w-full gap-3"):
                    name_input = ui.input(
                        t("admin_roles.name_input", request=request),
                        value=role_item.name if role_item else "",
                    ).props("outlined dense").classes("w-full")
                    if role_item is not None and role_item.is_system:
                        name_input.props("disable")
                        ui.label(t("admin_roles.system_name_hint", request=request)).classes(
                            "text-xs text-slate-500"
                        )

                    desc_input = ui.input(
                        t("admin_roles.desc_input", request=request),
                        value=role_item.description if role_item else "",
                    ).props("outlined dense").classes("w-full")

                    default_perms_select = ui.select(
                        options=perm_options,
                        value=list(role_item.default_permissions) if role_item else [],
                        multiple=True,
                        label=t("admin_roles.default_perms_input", request=request),
                    ).props("outlined dense use-chips").classes("w-full")

                async def handle_save() -> None:
                    raw_perms = (
                        default_perms_select.value
                        if isinstance(default_perms_select.value, (list, tuple, set))
                        else []
                    )
                    perms_list = list(dict.fromkeys(str(p).strip() for p in raw_perms if str(p).strip()))
                    try:
                        if is_edit and role_item is not None:
                            payload = RoleUpdateRequest(
                                name=None if role_item.is_system else (name_input.value or "").strip(),
                                description=(desc_input.value or "").strip(),
                                default_permissions=perms_list,
                            )
                            await update_role(role_item.id, payload, admin_id=admin_id)
                            notify_success(t("admin_roles.updated_msg", request=request))
                        else:
                            payload_create = RoleCreateRequest(
                                name=(name_input.value or "").strip(),
                                description=(desc_input.value or "").strip(),
                                default_permissions=perms_list,
                            )
                            await create_role(payload_create, admin_id=admin_id)
                            notify_success(t("admin_roles.created_msg", request=request))
                    except (ValidationError, ServiceError) as exc:
                        notify_error(exc, request=request)
                        return

                    dialog.close()
                    await load_roles()

                with ui.row().classes("w-full justify-end gap-2 mt-5"):
                    ui.button(t("common.cancel", request=request), on_click=dialog.close).props(
                        "flat color=grey-7 no-caps"
                    )
                    ui.button(t("common.save", request=request), on_click=handle_save).props(
                        "color=primary no-caps"
                    )

            dialog.open()

        async def handle_delete_role(role_id: str | None) -> None:
            role_item = state["roles_by_id"].get(str(role_id or ""))
            if role_item is None:
                return

            confirm_msg = (
                t(
                    "admin_roles.delete_confirm_with_users",
                    request=request,
                    name=role_item.name,
                    count=role_item.user_count,
                )
                if role_item.user_count > 0
                else t("admin_roles.delete_confirm_empty", request=request, name=role_item.name)
            )
            confirmed = await confirm_dialog(
                t("admin_roles.delete_confirm_title", request=request),
                confirm_msg,
                confirm_label=t("admin_roles.delete_btn", request=request),
                cancel_label=t("common.cancel", request=request),
                confirm_color="negative",
            )
            if not confirmed:
                return

            try:
                res = await delete_role(role_item.id, admin_id=admin_id)
            except ServiceError as exc:
                notify_error(exc, request=request)
                return

            if res.reassigned_users_count > 0:
                notify_success(
                    t(
                        "admin_roles.deleted_reassigned_msg",
                        request=request,
                        name=res.deleted_name,
                        count=res.reassigned_users_count,
                    )
                )
            else:
                notify_success(t("admin_roles.deleted_msg", request=request, name=res.deleted_name))
            await load_roles()

        async def handle_edit_event(e) -> None:
            role_item = state["roles_by_id"].get(str(e.args or ""))
            if role_item is not None:
                await open_role_dialog(role_item)

        async def handle_delete_event(e) -> None:
            await handle_delete_role(str(e.args or ""))

        async def handle_row_click(e) -> None:
            if isinstance(e.args, list) and len(e.args) > 1 and isinstance(e.args[1], dict):
                role_id = e.args[1].get("id")
                role_item = state["roles_by_id"].get(str(role_id or ""))
                if role_item is not None:
                    await open_role_dialog(role_item)

        add_btn.on_click(lambda: open_role_dialog(None))
        search_btn.on_click(load_roles)
        search_input.on("keydown.enter", load_roles)
        table.on("edit_role", handle_edit_event)
        table.on("delete_role", handle_delete_event)
        table.on("rowClick", handle_row_click)

        ui.timer(0.01, load_roles, once=True)
