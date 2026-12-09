# import modules
from typing import Any

# Service Dashboard Sidebar Menu Tree (Method 2: Centralized hierarchy & order)
# - Order here directly controls top-to-bottom sidebar placement.
# - `/profile` and `/signout` live in the top header and are intentionally omitted here.
# - Add `children: [...]` on any entry to create 2-depth or multi-depth collapsible submenus.
# - Optional `roles` / `permissions` per item or group automatically filters visibility per user.
#
# Example custom menu / multi-depth submenu:
# {
#     "label": "서비스 메뉴",
#     "icon": "apps",
#     "children": [
#         {"label": "내 주문", "path": "/orders", "icon": "receipt_long"},
#     ],
# }
SERVICE_MENU_ITEMS: list[dict[str, Any]] = [
    {
        "label_key": "dashboard.service_title",
        "label": "내 대시보드",
        "path": "/dashboard",
        "icon": "dashboard",
    },
]
