# import modules
from typing import Any
from .. import get_api_docs_urls

_, _ADMIN_DOCS_URL = get_api_docs_urls()

# Admin Dashboard Sidebar Menu Tree (Method 2: Centralized hierarchy & order)
# - Order here directly controls top-to-bottom sidebar placement.
# - Add `children: [...]` on any entry to create 2-depth or multi-depth collapsible submenus.
# - Optional `roles` / `permissions` per item or group automatically filters visibility per user.
# - Built-in core pages (`/admins/tasks/scheduler`, `/admins/tasks/background`,
#   `/admins/system-logs`, `/admins/access-control`) are provided by `strelka.views.admins` by default:
#   - Override any of them by defining `@admin_page("/tasks/scheduler")` etc. in `views/admins/`
#     (you can import `render_tasks_scheduler_content` to reuse/extend the built-in UI).
#   - Exclude a built-in page completely via `settings.ADMIN_VIEWS["exclude"]` AND remove
#     its entry from `ADMIN_MENU_ITEMS` below so `validate_menus()` stays clean.
#
# Example multi-depth submenu:
# {
#     "label": "보안 및 감사",
#     "icon": "security",
#     "children": [
#         {"label": "감사 로그", "path": "/admins/audit-logs", "icon": "history"},
#     ],
# }
ADMIN_MENU_ITEMS: list[dict[str, Any]] = [
    {
        "label_key": "admin.menu.dashboard",
        "label": "대시보드",
        "path": "/admins",
        "icon": "dashboard",
    },
    {
        "label_key": "admin.menu.accounts",
        "label": "계정 관리",
        "icon": "manage_accounts",
        "children": [
            {
                "label_key": "admin.menu.users",
                "label": "회원 관리",
                "path": "/admins/users",
                "icon": "group",
            },
            {
                "label_key": "admin.menu.roles",
                "label": "역할 관리",
                "path": "/admins/roles",
                "icon": "badge",
            },
            {
                "label_key": "admin.menu.permissions",
                "label": "권한 관리",
                "path": "/admins/permissions",
                "icon": "verified_user",
            },
        ],
    },
    {
        "label_key": "admin.menu.tasks",
        "label": "작업 관리",
        "icon": "tune",
        "children": [
            {
                "label_key": "admin.menu.tasks_scheduler",
                "label": "스케줄러",
                "path": "/admins/tasks/scheduler",
                "icon": "schedule",
            },
            {
                "label_key": "admin.menu.tasks_background",
                "label": "백그라운드 작업",
                "path": "/admins/tasks/background",
                "icon": "bolt",
            },
        ],
    },
    {
        "label_key": "admin.menu.security_logs",
        "label": "보안 및 로그",
        "icon": "security",
        "children": [
            {
                "label_key": "admin.menu.audit_logs",
                "label": "감사 로그",
                "path": "/admins/audit-logs",
                "icon": "history",
            },
            {
                "label_key": "admin.menu.system_logs",
                "label": "시스템 로그",
                "path": "/admins/system-logs",
                "icon": "terminal",
                "permissions": ("admin.system_logs.view",),
            },
            {
                "label_key": "admin.menu.access_control",
                "label": "접근 제어",
                "path": "/admins/access-control",
                "icon": "gpp_bad",
                "permissions": ("admin.access_control.view",),
            },
        ],
    },
    {
        "label_key": "admin.menu.api_docs",
        "label": "Admin API 문서",
        "path": _ADMIN_DOCS_URL,
        "icon": "description",
        "new_tab": True,
    },
]
