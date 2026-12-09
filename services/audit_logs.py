__all__ = [
    "AuditKpiDefinition",
    "DEFAULT_AUDIT_KPI_DEFINITIONS",
    "PERFORMANCE_AUDIT_KPI_PRESET",
    "SECURITY_AUDIT_KPI_PRESET",
    "build_audit_query",
    "compute_audit_kpis",
    "get_audit_db",
    "get_audit_db_status",
    "get_audit_log_detail",
    "list_audit_logs",
    "reconnect_and_migrate_audit_logs",
    "reconnect_audit_db",
    "to_audit_log_response",
]

# import modules
import asyncio
import inspect
import re

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from strelka.databases import get_db_conn, reconnect_db_conn
from strelka.databases.models.mongo.audit import AuditLog
from strelka.exceptions import (
    NotFoundError,
    ServiceUnavailableError,
)
from strelka.middlewares.audit_fallback import (
    flush_audit_fallback_logs,
    get_audit_fallback_config,
    get_audit_fallback_status,
    is_audit_circuit_open,
    is_audit_configured,
    reset_audit_circuit,
    trip_audit_circuit,
)
from schemas.audit_logs import (
    AuditKpiMetric,
    AuditLogListResponse,
    AuditLogResponse,
)


@dataclass
class AuditKpiDefinition:
    """
    Extensible KPI descriptor for /admins/audit-logs.

    Projects can pick from ready-made presets (`DEFAULT_AUDIT_KPI_DEFINITIONS`,
    `SECURITY_AUDIT_KPI_PRESET`, `PERFORMANCE_AUDIT_KPI_PRESET`), mix items,
    or add custom MongoDB queries/async evaluators (`evaluator(collection, base_query) -> str`)
    without rewriting the Audit Log view layout.

    Supported built-in `aggregator` values:
    - "count": document count matching `base_query` + `extra_match`
    - "avg_exec_time": average `exec_time` in ms
    - "max_exec_time": maximum `exec_time` in ms
    - "success_rate": percentage of `extra_match` (default 2xx) over `base_query`
    - "distinct_count": distinct count for `distinct_field`
    """

    key: str
    label: str
    label_key: str | None = None
    color: str = "text-slate-900"
    subtitle: str | None = None
    filter_patch: dict[str, Any] = field(default_factory=dict)
    aggregator: str = "count"
    extra_match: dict[str, Any] | None = None
    distinct_field: str | None = None
    evaluator: Callable[[Any, dict[str, Any]], Awaitable[str]] | None = None


# 1) Balanced Operations & Security Preset (Default)
DEFAULT_AUDIT_KPI_DEFINITIONS: tuple[AuditKpiDefinition, ...] = (
    AuditKpiDefinition(
        key="total_logs",
        label_key="admin_audit.kpi_total",
        label="조회 로그 수",
        color="text-slate-900",
        filter_patch={"status_group": "all", "min_exec_time": None},
        aggregator="count",
    ),
    AuditKpiDefinition(
        key="client_errors",
        label_key="admin_audit.kpi_4xx",
        label="클라이언트 오류 (4xx)",
        color="text-amber-600",
        filter_patch={"status_group": "4xx", "min_exec_time": None},
        aggregator="count",
        extra_match={"status_code": {"$gte": 400, "$lt": 500}},
    ),
    AuditKpiDefinition(
        key="server_errors",
        label_key="admin_audit.kpi_5xx",
        label="서버 오류 (5xx)",
        color="text-rose-600",
        filter_patch={"status_group": "5xx", "min_exec_time": None},
        aggregator="count",
        extra_match={"status_code": {"$gte": 500}},
    ),
    AuditKpiDefinition(
        key="avg_exec_time",
        label_key="admin_audit.kpi_avg_time",
        label="평균 처리 시간",
        color="text-blue-600",
        filter_patch={},
        aggregator="avg_exec_time",
    ),
    AuditKpiDefinition(
        key="slow_requests",
        label_key="admin_audit.kpi_slow",
        label="느린 요청 (≥1000ms)",
        color="text-orange-600",
        filter_patch={"status_group": "all", "min_exec_time": 1000.0},
        aggregator="count",
        extra_match={"exec_time": {"$gte": 1000.0}},
    ),
)

# 2) Security-Focused Preset (Ready to swap in or cherry-pick)
SECURITY_AUDIT_KPI_PRESET: tuple[AuditKpiDefinition, ...] = (
    AuditKpiDefinition(
        key="total_logs",
        label_key="admin_audit.kpi_total",
        label="조회 로그 수",
        color="text-slate-900",
        filter_patch={"status_group": "all", "min_exec_time": None},
        aggregator="count",
    ),
    AuditKpiDefinition(
        key="auth_denied",
        label_key="admin_audit.kpi_auth_denied",
        label="인증/권한 거부 (401/403)",
        color="text-rose-600",
        filter_patch={"status_group": "4xx", "min_exec_time": None},
        aggregator="count",
        extra_match={"status_code": {"$in": [401, 403]}},
    ),
    AuditKpiDefinition(
        key="write_ops",
        label_key="admin_audit.kpi_write_ops",
        label="데이터 변경 요청",
        color="text-indigo-600",
        filter_patch={},
        aggregator="count",
        extra_match={"method": {"$in": ["POST", "PUT", "PATCH", "DELETE"]}},
    ),
    AuditKpiDefinition(
        key="distinct_ips",
        label_key="admin_audit.kpi_distinct_ips",
        label="고유 접근 IP 수",
        color="text-slate-700",
        filter_patch={},
        aggregator="distinct_count",
        distinct_field="client_ip",
    ),
)

# 3) Performance / SLA Monitoring Preset (Ready to swap in or cherry-pick)
PERFORMANCE_AUDIT_KPI_PRESET: tuple[AuditKpiDefinition, ...] = (
    AuditKpiDefinition(
        key="total_logs",
        label_key="admin_audit.kpi_total",
        label="조회 로그 수",
        color="text-slate-900",
        filter_patch={"status_group": "all", "min_exec_time": None},
        aggregator="count",
    ),
    AuditKpiDefinition(
        key="success_rate",
        label_key="admin_audit.kpi_success_rate",
        label="성공 응답률 (2xx)",
        color="text-emerald-600",
        filter_patch={"status_group": "2xx", "min_exec_time": None},
        aggregator="success_rate",
        extra_match={"status_code": {"$gte": 200, "$lt": 300}},
    ),
    AuditKpiDefinition(
        key="avg_exec_time",
        label_key="admin_audit.kpi_avg_time",
        label="평균 처리 시간",
        color="text-blue-600",
        filter_patch={},
        aggregator="avg_exec_time",
    ),
    AuditKpiDefinition(
        key="max_exec_time",
        label_key="admin_audit.kpi_max_time",
        label="최대 처리 시간",
        color="text-purple-600",
        filter_patch={},
        aggregator="max_exec_time",
    ),
    AuditKpiDefinition(
        key="slow_requests",
        label_key="admin_audit.kpi_slow",
        label="느린 요청 (≥1000ms)",
        color="text-orange-600",
        filter_patch={"status_group": "all", "min_exec_time": 1000.0},
        aggregator="count",
        extra_match={"exec_time": {"$gte": 1000.0}},
    ),
)


def get_audit_db():
    audit_db = get_db_conn(alias="audit")
    if audit_db is None or getattr(audit_db, "db", None) is None:
        if is_audit_configured():
            raise ServiceUnavailableError(
                "Audit database ('audit') is unavailable or disconnected.",
                code="DATABASE_UNAVAILABLE",
            )
        raise ServiceUnavailableError(
            "Audit database ('audit') is not configured.",
            code="AUDIT_DB_NOT_CONFIGURED",
        )
    return audit_db


def _get_audit_collection():
    if is_audit_circuit_open():
        raise ServiceUnavailableError(
            "Audit database ('audit') is unavailable or disconnected.",
            code="DATABASE_UNAVAILABLE",
        )
    audit_db = get_audit_db()
    collection_name = getattr(getattr(AuditLog, "Settings", None), "name", "audit_logs")
    return audit_db, audit_db.db[collection_name]


def get_audit_db_status() -> dict[str, Any]:
    return get_audit_fallback_status()


async def reconnect_audit_db() -> dict[str, Any]:
    if not is_audit_configured():
        raise ServiceUnavailableError(
            "Audit database ('audit') is not configured in settings.DATABASES.",
            code="AUDIT_DB_NOT_CONFIGURED",
        )
    ok, err_msg = await reconnect_db_conn(alias="audit")
    if not ok:
        trip_audit_circuit(err_msg)
        raise ServiceUnavailableError(
            err_msg or "Audit database ('audit') is unavailable.",
            code="DATABASE_UNAVAILABLE",
        )
    reset_audit_circuit()
    return get_audit_fallback_status()


async def reconnect_and_migrate_audit_logs() -> dict[str, Any]:
    return await flush_audit_fallback_logs()


def build_audit_query(
    *,
    search: str | None = None,
    method: str | None = None,
    status_group: str | None = None,
    status_code: int | None = None,
    status_codes: Sequence[int] | None = None,
    window_hours: int | None = None,
    accessor_id: str | None = None,
    min_exec_time: float | None = None,
) -> dict[str, Any]:
    clauses: list[dict[str, Any]] = []

    if search and search.strip():
        escaped = re.escape(search.strip())
        regex = {"$regex": escaped, "$options": "i"}
        clauses.append(
            {
                "$or": [
                    {"path": regex},
                    {"accessor": regex},
                    {"accessor_id": regex},
                    {"client_ip": regex},
                    {"request_id": regex},
                ]
            }
        )

    if method and method.strip() and method.strip().upper() != "ALL":
        clauses.append({"method": method.strip().upper()})

    if accessor_id and accessor_id.strip():
        clauses.append({"accessor_id": accessor_id.strip()})

    resolved_codes: list[int] = []
    if status_codes:
        for code in status_codes:
            code_int = int(code)
            if code_int not in resolved_codes:
                resolved_codes.append(code_int)
    if status_code is not None:
        code_int = int(status_code)
        if code_int not in resolved_codes:
            resolved_codes.append(code_int)

    if len(resolved_codes) == 1:
        clauses.append({"status_code": resolved_codes[0]})
    elif len(resolved_codes) > 1:
        clauses.append({"status_code": {"$in": resolved_codes}})
    elif status_group:
        normalized_group = status_group.strip().lower()
        if normalized_group == "2xx":
            clauses.append({"status_code": {"$gte": 200, "$lt": 300}})
        elif normalized_group == "3xx":
            clauses.append({"status_code": {"$gte": 300, "$lt": 400}})
        elif normalized_group == "4xx":
            clauses.append({"status_code": {"$gte": 400, "$lt": 500}})
        elif normalized_group == "5xx":
            clauses.append({"status_code": {"$gte": 500, "$lt": 600}})
        elif normalized_group == "errors":
            clauses.append({"status_code": {"$gte": 400}})

    if window_hours is not None and int(window_hours) > 0:
        clauses.append(
            {"created_at": {"$gte": datetime.now() - timedelta(hours=int(window_hours))}}
        )

    if min_exec_time is not None and float(min_exec_time) > 0:
        clauses.append({"exec_time": {"$gte": float(min_exec_time)}})

    if not clauses:
        return {}
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


def _merge_match(base_query: dict[str, Any], extra_match: dict[str, Any] | None) -> dict[str, Any]:
    if not extra_match:
        return base_query
    if not base_query:
        return dict(extra_match)
    return {"$and": [base_query, extra_match]}


def to_audit_log_response(doc: dict[str, Any]) -> AuditLogResponse:
    created_at = doc.get("created_at")
    if not isinstance(created_at, datetime):
        created_at = datetime.now()
    raw_query_params = doc.get("query_params")
    if isinstance(raw_query_params, dict):
        query_params = list(raw_query_params.items())
    elif isinstance(raw_query_params, list):
        query_params = raw_query_params
    else:
        query_params = []

    return AuditLogResponse(
        id=str(doc.get("_id", "")),
        request_id=str(doc.get("request_id") or ""),
        accessor=str(doc.get("accessor") or "Anonymous"),
        accessor_id=str(doc["accessor_id"]) if doc.get("accessor_id") is not None else None,
        client_ip=str(doc.get("client_ip") or "-"),
        user_agent=str(doc.get("user_agent") or ""),
        method=str(doc.get("method") or "-").upper(),
        path=str(doc.get("path") or "/"),
        path_params=doc.get("path_params") if isinstance(doc.get("path_params"), dict) else {},
        query_params=query_params,
        payload=doc.get("payload") if isinstance(doc.get("payload"), dict) else {},
        status_code=int(doc.get("status_code") or 0),
        exec_time=float(doc.get("exec_time") or 0.0),
        created_at=created_at,
    )


async def compute_audit_kpis(
    collection: Any,
    base_query: dict[str, Any],
    *,
    kpi_definitions: Sequence[AuditKpiDefinition] | None = None,
    total_count: int | None = None,
    filtered_query: dict[str, Any] | None = None,
) -> list[AuditKpiMetric]:
    definitions = kpi_definitions if kpi_definitions is not None else DEFAULT_AUDIT_KPI_DEFINITIONS
    latency_base_query = filtered_query if filtered_query is not None else base_query

    async def _eval_kpi(kpi: AuditKpiDefinition) -> AuditKpiMetric:
        if kpi.evaluator is not None:
            val = await kpi.evaluator(collection, base_query)
        elif kpi.aggregator == "count":
            if not kpi.extra_match and total_count is not None:
                count_val = total_count
            else:
                count_val = await collection.count_documents(_merge_match(base_query, kpi.extra_match))
            val = f"{int(count_val):,}"
        elif kpi.aggregator == "avg_exec_time":
            match_filter = _merge_match(latency_base_query, kpi.extra_match)
            pipeline: list[dict[str, Any]] = []
            if match_filter:
                pipeline.append({"$match": match_filter})
            pipeline.append({"$group": {"_id": None, "avg_ms": {"$avg": "$exec_time"}}})
            agg_cursor = collection.aggregate(pipeline)
            if inspect.isawaitable(agg_cursor):
                agg_cursor = await agg_cursor
            agg_rows = await agg_cursor.to_list(length=1)
            avg_ms = float(agg_rows[0]["avg_ms"]) if agg_rows and agg_rows[0].get("avg_ms") is not None else 0.0
            val = f"{avg_ms:.1f} ms"
        elif kpi.aggregator == "max_exec_time":
            match_filter = _merge_match(latency_base_query, kpi.extra_match)
            pipeline = []
            if match_filter:
                pipeline.append({"$match": match_filter})
            pipeline.append({"$group": {"_id": None, "max_ms": {"$max": "$exec_time"}}})
            agg_cursor = collection.aggregate(pipeline)
            if inspect.isawaitable(agg_cursor):
                agg_cursor = await agg_cursor
            agg_rows = await agg_cursor.to_list(length=1)
            max_ms = float(agg_rows[0]["max_ms"]) if agg_rows and agg_rows[0].get("max_ms") is not None else 0.0
            val = f"{max_ms:.1f} ms"
        elif kpi.aggregator == "success_rate":
            base_total = total_count if total_count is not None else await collection.count_documents(base_query)
            if not base_total:
                val = "0.0%"
            else:
                success_match = kpi.extra_match or {"status_code": {"$gte": 200, "$lt": 300}}
                success_cnt = await collection.count_documents(_merge_match(base_query, success_match))
                val = f"{(float(success_cnt) / float(base_total)) * 100.0:.1f}%"
        elif kpi.aggregator == "distinct_count":
            target_field = kpi.distinct_field or "client_ip"
            distinct_vals = await collection.distinct(target_field, _merge_match(base_query, kpi.extra_match))
            val = f"{len([v for v in distinct_vals if v is not None]):,}"
        else:
            count_val = await collection.count_documents(_merge_match(base_query, kpi.extra_match))
            val = f"{int(count_val):,}"

        return AuditKpiMetric(
            key=kpi.key,
            label_key=kpi.label_key,
            label=kpi.label,
            value=val,
            color=kpi.color,
            subtitle=kpi.subtitle,
            filter_patch=dict(kpi.filter_patch) if kpi.filter_patch else None,
        )

    if not definitions:
        return []
    return list(await asyncio.gather(*(_eval_kpi(kpi) for kpi in definitions)))


async def list_audit_logs(
    *,
    search: str | None = None,
    method: str | None = None,
    status_group: str | None = None,
    status_code: int | None = None,
    status_codes: Sequence[int] | None = None,
    window_hours: int | None = None,
    accessor_id: str | None = None,
    min_exec_time: float | None = None,
    limit: int = 20,
    offset: int = 0,
    include_kpis: bool = True,
    kpi_definitions: Sequence[AuditKpiDefinition] | None = None,
) -> AuditLogListResponse:
    audit_db, collection = _get_audit_collection()
    query = build_audit_query(
        search=search,
        method=method,
        status_group=status_group,
        status_code=status_code,
        status_codes=status_codes,
        window_hours=window_hours,
        accessor_id=accessor_id,
        min_exec_time=min_exec_time,
    )

    kpi_base_query = build_audit_query(
        search=search,
        method=method,
        window_hours=window_hours,
        accessor_id=accessor_id,
    )

    safe_limit = max(1, min(int(limit), 200))
    safe_offset = max(0, int(offset))
    query_timeout = get_audit_fallback_config()["query_timeout_seconds"]

    async def _fetch_logs():
        total_cnt = int(await collection.count_documents(query))
        cursor = (
            collection.find(query)
            .sort([("created_at", -1), ("_id", -1)])
            .skip(safe_offset)
            .limit(safe_limit)
        )
        docs = await cursor.to_list(length=safe_limit)
        parsed_items = [to_audit_log_response(doc) for doc in docs]
        computed_kpis = (
            await compute_audit_kpis(
                collection,
                kpi_base_query,
                kpi_definitions=kpi_definitions,
                total_count=total_cnt if kpi_base_query == query else None,
                filtered_query=query,
            )
            if include_kpis
            else []
        )
        return total_cnt, parsed_items, computed_kpis

    try:
        total, items, kpis = await asyncio.wait_for(_fetch_logs(), timeout=query_timeout)
    except Exception as exc:
        try:
            if hasattr(audit_db, "_raise_runtime_error"):
                audit_db._raise_runtime_error(exc)
        except ServiceUnavailableError as svc_exc:
            trip_audit_circuit(str(exc))
            raise svc_exc
        if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
            trip_audit_circuit(str(exc))
            raise ServiceUnavailableError(
                "Database 'audit' timed out.",
                code="DATABASE_TIMEOUT",
            ) from exc
        raise

    return AuditLogListResponse(
        total=total,
        limit=safe_limit,
        offset=safe_offset,
        items=items,
        kpis=kpis,
    )


async def get_audit_log_detail(request_id: str) -> AuditLogResponse:
    audit_db, collection = _get_audit_collection()
    query_timeout = get_audit_fallback_config()["query_timeout_seconds"]
    try:
        doc = await asyncio.wait_for(
            collection.find_one({"request_id": request_id}),
            timeout=query_timeout,
        )
    except Exception as exc:
        try:
            if hasattr(audit_db, "_raise_runtime_error"):
                audit_db._raise_runtime_error(exc)
        except ServiceUnavailableError as svc_exc:
            trip_audit_circuit(str(exc))
            raise svc_exc
        if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
            trip_audit_circuit(str(exc))
            raise ServiceUnavailableError(
                "Database 'audit' timed out.",
                code="DATABASE_TIMEOUT",
            ) from exc
        raise
    if doc is None:
        raise NotFoundError(
            "Audit log entry not found.",
            code="AUDIT_LOG_NOT_FOUND",
        )
    return to_audit_log_response(doc)
