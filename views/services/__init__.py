__all__ = [
    "SERVICE_MENU_ITEMS",
    "KpiCardItem",
    "admin_layout",
    "build_table_columns",
    "complete_nicegui_signin",
    "confirm_dialog",
    "field_label",
    "get_request_user",
    "get_service_menu_items",
    "loading_scope",
    "nicegui_signout",
    "notify_error",
    "notify_info",
    "notify_success",
    "notify_warning",
    "render_card_skeleton",
    "render_kpi_cards",
    "render_kpi_skeleton",
    "render_loading_spinner",
    "render_table_skeleton",
    "sanitize_next_url",
    "service_dashboard_layout",
    "service_layout",
    "service_page",
    "set_loading",
    "sidebar_layout",
    "static_url",
    "t",
    "ui",
    "validate_menus",
]

# import modules
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from fastapi import Request
from typing import Any
from strelka.views import (
    collect_menu_paths,
    get_registered_service_menus,
    register_service_menu,
    resolve_menu_tree,
    strelka_page,
    validate_menu_tree,
)
from .. import (
    KpiCardItem,
    admin_layout,
    build_table_columns,
    complete_nicegui_signin,
    confirm_dialog,
    field_label,
    get_request_user,
    loading_scope,
    nicegui_signout,
    notify_error,
    notify_info,
    notify_success,
    notify_warning,
    render_card_skeleton,
    render_kpi_cards,
    render_kpi_skeleton,
    render_loading_spinner,
    render_table_skeleton,
    sanitize_next_url,
    service_layout,
    set_loading,
    sidebar_layout,
    static_url,
    t,
    ui,
)
from .menus import SERVICE_MENU_ITEMS


def validate_menus() -> list[str]:
    """Validate that internal routes configured in SERVICE_MENU_ITEMS exist as registered pages."""
    return validate_menu_tree("service", SERVICE_MENU_ITEMS)


def get_service_menu_items(user: Any = None, *, request: Request | None = None) -> list[dict[str, Any]]:
    """
    Resolve hierarchical SERVICE_MENU_ITEMS from views/services/menus.py and append any extra
    @service_page auto-registered items not already defined in SERVICE_MENU_ITEMS.
    """
    primary = resolve_menu_tree(SERVICE_MENU_ITEMS, user=user, request=request)
    known_in_tree = collect_menu_paths(SERVICE_MENU_ITEMS)

    registered = get_registered_service_menus(user=user, request=request)
    extra_registered = [
        item for item in registered if str(item.get("path") or "").strip() not in known_in_tree
    ]
    return [*primary, *extra_registered]


@contextmanager
def service_dashboard_layout(
    *,
    title: str | None = None,
    brand_title: str | None = None,
    request: Request | None = None,
    user: Any = None,
    menu_items: Sequence[dict[str, Any]] | None = None,
    **kwargs,
) -> Iterator[Any]:
    resolved_user = user if user is not None else get_request_user(request)
    resolved_menu = (
        list(menu_items)
        if menu_items is not None
        else get_service_menu_items(user=resolved_user, request=request)
    )
    with sidebar_layout(
        title=title or t("dashboard.service_title", request=request),
        brand_title=brand_title or t("common.brand", request=request),
        menu_items=resolved_menu,
        back_path="/",
        back_label=t("nav.home", request=request),
        request=request,
        user=resolved_user,
        **kwargs,
    ) as handle:
        yield handle


def service_page(
    path: str,
    *,
    auth_required: bool = False,
    roles: str | Sequence[str] | None = None,
    permissions: str | Sequence[str] | None = None,
    guest_only: bool = False,
    signin_path: str = "/signin",
    home_path: str = "/",
    forbidden_redirect_seconds: int | None = None,
    menu_label: str | None = None,
    menu_label_key: str | None = None,
    menu_icon: str = "circle",
    menu_order: int = 100,
    show_in_menu: bool = True,
    **kwargs,
):
    """
    Decorator for service NiceGUI pages under views/services/ and views/.
    - Supports declarative route guards: auth_required, roles, permissions, guest_only.
    - Configure sidebar menu order & nested submenus centrally in views/services/menus.py
      (optional `menu_label`/`menu_label_key` fallback registration still works if omitted from menus.py).
    """
    normalized = path.strip("/")
    resolved_path = f"/{normalized}" if normalized else "/"

    if show_in_menu and (menu_label or menu_label_key):
        register_service_menu(
            resolved_path,
            label=menu_label,
            label_key=menu_label_key,
            icon=menu_icon,
            order=menu_order,
            roles=roles,
            permissions=permissions,
        )

    return strelka_page(
        path=resolved_path,
        auth_required=auth_required,
        roles=roles,
        permissions=permissions,
        guest_only=guest_only,
        signin_path=signin_path,
        home_path=home_path,
        forbidden_redirect_seconds=forbidden_redirect_seconds,
        **kwargs,
    )
