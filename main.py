# import modules
import os

from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI
from importlib import import_module
from strelka import get_api_base_prefix, settings
from strelka.authentications import require_admin
from strelka.databases import DBConnectionManager
from strelka.exceptions import register_exception_handlers
from strelka.middlewares.access_control import StrelkaAccessControlMiddleware
from strelka.middlewares.audit import StrelkaAuditLogMiddleware
from strelka.middlewares.authentication import (
    AuthenticationMiddleware,
    StrelkaBackends,
)
from strelka.middlewares.cors import CORSMiddleware
from strelka.middlewares.session import SessionMiddleware
from strelka.notifications import start_notification_worker, stop_notification_worker
from strelka.routers import register_builtin_admin_routers
from strelka.tasks import get_task_manager, register_builtin_tasks
from strelka.views import register_builtin_admin_views, setup_nicegui

SECRET_KEY = settings.require_secret_key()
APP_NAME = settings.get_app_name()
ADMIN_APP_NAME = settings.get_admin_app_name()
API_PREFIX = get_api_base_prefix()
db_manager = DBConnectionManager.get_instance()


@asynccontextmanager
async def app_lifespan(app: FastAPI):
    async with db_manager.preflight(app):
        # 1) Synchronize RBAC defaults & code-declared permissions when auth/RBAC module is installed
        try:
            from services.rbac import sync_rbac_defaults_and_permissions
        except ImportError:
            sync_rbac_defaults_and_permissions = None
        if callable(sync_rbac_defaults_and_permissions):
            await sync_rbac_defaults_and_permissions()

        # 2) Start non-blocking notification dispatcher worker
        await start_notification_worker()

        # 3) Register built-in tasks and auto-import custom tasks/*.py modules
        task_manager = get_task_manager()
        register_builtin_tasks(task_manager)

        if os.path.isdir("tasks"):
            for root, dirs, files in os.walk("tasks"):
                dirs[:] = sorted(d for d in dirs if not d.startswith("__"))
                rel_root = os.path.relpath(root, "tasks")
                for filename in sorted(files):
                    if filename.startswith("__") or not filename.endswith(".py"):
                        continue
                    mod_stem = filename[:-3]
                    mod_path = (
                        f"tasks.{mod_stem}"
                        if rel_root == "."
                        else f"tasks.{rel_root.replace(os.sep, '.')}.{mod_stem}"
                    )
                    import_module(mod_path)

        try:
            from tasks import register_default_tasks
        except ImportError:
            register_default_tasks = None
        if callable(register_default_tasks):
            register_default_tasks(task_manager)

        await task_manager.start()
        try:
            yield
        finally:
            await task_manager.stop()
            await stop_notification_worker()


service_app = FastAPI(
    title=APP_NAME,
    description=f"{APP_NAME} Service Application",
    docs_url=f"{API_PREFIX}/docs",
    redoc_url=f"{API_PREFIX}/redoc",
    openapi_url=f"{API_PREFIX}/openapi.json",
    lifespan=app_lifespan,
)
admin_app = FastAPI(
    title=ADMIN_APP_NAME,
    description=f"{ADMIN_APP_NAME} Application",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    dependencies=[Depends(require_admin)],
)

register_exception_handlers(service_app)
register_exception_handlers(admin_app)

# ---------------------------------------------------------------------------
# Auto-discover custom API routers under `routers/`
# - routers/services/<name>.py -> {API_PREFIX}/<name>/...
# - routers/admins/<name>.py   -> {API_PREFIX}/admins/<name>/...
# ---------------------------------------------------------------------------
mounted_admin_prefixes: list[str] = []
if os.path.isdir("routers"):
    for router_package in sorted(os.listdir("routers")):
        if router_package.startswith("__"):
            continue
        pkg_path = os.path.join("routers", router_package)
        if os.path.isdir(pkg_path):
            for router_file in sorted(os.listdir(pkg_path)):
                if router_file.startswith("__") or not router_file.endswith(".py"):
                    continue
                router_name = router_file[:-3]
                module = import_module(f"routers.{router_package}.{router_name}")
                if hasattr(module, "router"):
                    if router_package == "admins":
                        prefix = f"/{router_name}"
                        admin_app.include_router(router=getattr(module, "router"), prefix=prefix)
                        mounted_admin_prefixes.append(prefix)
                    else:
                        service_app.include_router(
                            router=getattr(module, "router"),
                            prefix=f"{API_PREFIX}/{router_name}",
                        )
        elif router_package.endswith(".py"):
            router_name = router_package[:-3]
            module = import_module(f"routers.{router_name}")
            if hasattr(module, "router"):
                if router_name == "admin":
                    admin_app.include_router(router=getattr(module, "router"))
                else:
                    service_app.include_router(
                        router=getattr(module, "router"),
                        prefix=API_PREFIX,
                    )

register_builtin_admin_routers(admin_app, skip_prefixes=mounted_admin_prefixes)

# ---------------------------------------------------------------------------
# Auto-discover NiceGUI pages under `views/` (when NICEGUI["enabled"] is True)
# ---------------------------------------------------------------------------
nicegui_cfg = settings.get("NICEGUI") or {}
nicegui_enabled = bool(nicegui_cfg.get("enabled", True))

if nicegui_enabled and os.path.isdir("views"):
    imported_view_packages: set[str] = set()
    for root, dirs, files in os.walk("views"):
        dirs[:] = sorted(d for d in dirs if not d.startswith("__"))
        rel_root = os.path.relpath(root, "views")
        for filename in sorted(files):
            if filename.startswith("__") or not filename.endswith(".py"):
                continue
            mod_stem = filename[:-3]
            if rel_root == ".":
                import_module(f"views.{mod_stem}")
            else:
                sub_pkg = rel_root.replace(os.sep, ".")
                import_module(f"views.{sub_pkg}.{mod_stem}")
                imported_view_packages.add(sub_pkg.split(".")[0])

    if os.path.isdir(os.path.join("views", "admins")):
        register_builtin_admin_views()

    for top_pkg in sorted(imported_view_packages):
        pkg_mod = import_module(f"views.{top_pkg}")
        validator = getattr(pkg_mod, "validate_menus", None)
        if callable(validator):
            validator()

# Mount admin_app under versioned API prefix (e.g., /api/v1/admins)
service_app.mount(app=admin_app, path=f"{API_PREFIX}/admins")

# Mount middleware stack on service_app (last added = outermost)
auth_cfg = settings.get("AUTH") or {}
cors_cfg = settings.get("CORS") or {}

service_app.add_middleware(middleware_class=StrelkaAuditLogMiddleware)
service_app.add_middleware(middleware_class=StrelkaAccessControlMiddleware)
service_app.add_middleware(middleware_class=AuthenticationMiddleware, backend=StrelkaBackends())
service_app.add_middleware(
    middleware_class=SessionMiddleware,
    secret_key=SECRET_KEY,
    session_cookie=auth_cfg.get("session_cookie_name", "strelka_session"),
    max_age=auth_cfg.get("session_cookie_max_age", auth_cfg.get("session_ttl", 86400)),
    same_site=auth_cfg.get("session_cookie_same_site", "lax"),
    https_only=auth_cfg.get("session_cookie_https_only", False),
)
if cors_cfg.get("enabled", False):
    service_app.add_middleware(
        middleware_class=CORSMiddleware,
        allow_origins=cors_cfg.get("allow_origins", []),
        allow_credentials=cors_cfg.get("allow_credentials", False),
        allow_methods=cors_cfg.get("allow_methods", ["*"]),
        allow_headers=cors_cfg.get("allow_headers", ["*"]),
    )

# Setup NiceGUI static assets, one-time Redis session bridge & i18n routes, then run app
if nicegui_enabled:
    from nicegui import ui

    setup_nicegui(service_app)
    ui.run_with(
        app=service_app,
        title=str(nicegui_cfg.get("title") or APP_NAME),
    )
