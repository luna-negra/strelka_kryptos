__all__ = [
    "collect_system_resources",
    "get_admin_dashboard_overview",
    "get_audit_anomaly_metrics",
    "get_security_and_account_summary",
    "get_system_health_overview",
]

# import modules
import asyncio

from datetime import datetime, timedelta
from sqlalchemy import func, select
from strelka.databases import get_db_conn
from strelka.databases.models.mongo.audit import AuditLog
from strelka.loggers import Logger
from strelka.middlewares.access_control import get_access_control_dashboard_metrics
from strelka.middlewares.audit_fallback import (
    get_audit_fallback_config,
    get_audit_fallback_status,
    is_audit_circuit_open,
    trip_audit_circuit,
)
from strelka.tools.system_health import (
    collect_system_resources,
    get_system_health_overview,
)
from models.users import Users
from schemas.admin_dashboard import (
    AdminDashboardOverviewResponse,
    AdminSecurityAccountSummary,
)

SYSTEM_LOGGER = Logger.loggers.get("system")


async def get_audit_anomaly_metrics(*, window_hours: int = 24) -> dict:
    resolved_hours = max(1, int(window_hours or 24))
    audit_connected = False
    client_error_count = 0
    server_error_count = 0
    auth_denied_count = 0

    audit_db = get_db_conn(alias="audit")
    if (
        not is_audit_circuit_open()
        and audit_db is not None
        and getattr(audit_db, "db", None) is not None
    ):
        try:
            query_timeout = get_audit_fallback_config()["query_timeout_seconds"]
            collection_name = getattr(getattr(AuditLog, "Settings", None), "name", "audit_logs")
            collection = audit_db.db[collection_name]
            since = datetime.now() - timedelta(hours=resolved_hours)
            base_match = {"created_at": {"$gte": since}}

            c4xx, c5xx, c_denied = await asyncio.wait_for(
                asyncio.gather(
                    collection.count_documents(
                        {**base_match, "status_code": {"$gte": 400, "$lt": 500}}
                    ),
                    collection.count_documents({**base_match, "status_code": {"$gte": 500}}),
                    collection.count_documents(
                        {**base_match, "status_code": {"$in": [401, 403]}}
                    ),
                ),
                timeout=query_timeout,
            )
            client_error_count = int(c4xx)
            server_error_count = int(c5xx)
            auth_denied_count = int(c_denied)
            audit_connected = True
        except Exception as exc:
            trip_audit_circuit(str(exc))
            if SYSTEM_LOGGER:
                SYSTEM_LOGGER.warning(f"failed to query audit security summary: {exc}")

    fallback_status = get_audit_fallback_status()
    return {
        "audit_connected": audit_connected,
        "audit_fallback_pending_count": int(fallback_status.get("pending_count") or 0),
        "audit_fallback_bytes": int(fallback_status.get("pending_bytes") or 0),
        "window_hours": resolved_hours,
        "anomaly_total": client_error_count + server_error_count,
        "client_error_count": client_error_count,
        "server_error_count": server_error_count,
        "auth_denied_count": auth_denied_count,
    }


async def get_security_and_account_summary(
    *,
    window_hours: int = 24,
    auto_block_window_hours: int | None = None,
) -> AdminSecurityAccountSummary:
    resolved_anomaly_hours = max(1, int(window_hours or 24))
    resolved_ac_hours = max(
        1,
        int(auto_block_window_hours if auto_block_window_hours is not None else resolved_anomaly_hours),
    )

    async def _fetch_user_counts() -> tuple[int, int, int]:
        storage_db = get_db_conn(alias="storage")
        if storage_db is None:
            return 0, 0, 0
        try:
            locked_rows = await storage_db.select(
                select(func.count(Users.id)).where(
                    Users.is_deleted.is_(False),
                    Users.failed_access >= Users.max_fail,
                )
            )
            inactive_rows = await storage_db.select(
                select(func.count(Users.id)).where(
                    Users.is_active.is_(False),
                    Users.is_deleted.is_(False),
                )
            )
            deleted_rows = await storage_db.select(
                select(func.count(Users.id)).where(Users.is_deleted.is_(True))
            )
            return (
                int(locked_rows[0]) if locked_rows else 0,
                int(inactive_rows[0]) if inactive_rows else 0,
                int(deleted_rows[0]) if deleted_rows else 0,
            )
        except Exception as exc:
            if SYSTEM_LOGGER:
                SYSTEM_LOGGER.warning(f"failed to query user security summary: {exc}")
            return 0, 0, 0

    async def _fetch_access_control_metrics() -> dict:
        try:
            return await get_access_control_dashboard_metrics(window_hours=resolved_ac_hours)
        except Exception as exc:
            if SYSTEM_LOGGER:
                SYSTEM_LOGGER.warning(f"failed to query access control dashboard metrics: {exc}")
            return {}

    (locked_users, inactive_users, deleted_users), audit_metrics, ac_metrics = await asyncio.gather(
        _fetch_user_counts(),
        get_audit_anomaly_metrics(window_hours=resolved_anomaly_hours),
        _fetch_access_control_metrics(),
    )

    return AdminSecurityAccountSummary(
        audit_connected=bool(audit_metrics.get("audit_connected", False)),
        audit_fallback_pending_count=int(audit_metrics.get("audit_fallback_pending_count") or 0),
        audit_fallback_bytes=int(audit_metrics.get("audit_fallback_bytes") or 0),
        window_hours=resolved_anomaly_hours,
        anomaly_total=int(audit_metrics.get("anomaly_total") or 0),
        client_error_count=int(audit_metrics.get("client_error_count") or 0),
        server_error_count=int(audit_metrics.get("server_error_count") or 0),
        auth_denied_count=int(audit_metrics.get("auth_denied_count") or 0),
        access_control_connected=bool(ac_metrics.get("cache_connected", False)),
        auto_block_window_hours=resolved_ac_hours,
        auto_blocked_ips_in_window=int(ac_metrics.get("auto_blocked_ips_in_window") or 0),
        auto_block_events_in_window=int(ac_metrics.get("auto_block_events_in_window") or 0),
        active_blocked_ips=int(ac_metrics.get("active_blocked_ips") or 0),
        suspicious_ips=int(ac_metrics.get("suspicious_ips") or 0),
        access_control_window_seconds=int(ac_metrics.get("window_seconds") or 60),
        locked_users=locked_users,
        inactive_users=inactive_users,
        deleted_users=deleted_users,
    )


async def get_admin_dashboard_overview(
    *,
    window_hours: int = 24,
    auto_block_window_hours: int | None = None,
) -> AdminDashboardOverviewResponse:
    system_health, security_summary = await asyncio.gather(
        get_system_health_overview(),
        get_security_and_account_summary(
            window_hours=window_hours,
            auto_block_window_hours=auto_block_window_hours,
        ),
    )

    return AdminDashboardOverviewResponse(
        system=system_health.system,
        databases=system_health.databases,
        security=security_summary,
    )
