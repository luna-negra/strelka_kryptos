__all__ = [
    "AdminDashboardOverviewResponse",
    "AdminSecurityAccountSummary",
    "AdminSystemHealthResponse",
    "DbHealthItem",
    "SystemResourceMetrics",
]

# import modules
from pydantic import BaseModel, Field
from strelka.schemas.system_health import (
    AdminSystemHealthResponse,
    DbHealthItem,
    SystemResourceMetrics,
)


class AdminSecurityAccountSummary(BaseModel):
    audit_connected: bool = False
    audit_fallback_pending_count: int = 0
    audit_fallback_bytes: int = 0
    window_hours: int = 24
    anomaly_total: int = 0
    client_error_count: int = 0
    server_error_count: int = 0
    auth_denied_count: int = 0
    access_control_connected: bool = False
    auto_block_window_hours: int = 24
    auto_blocked_ips_in_window: int = 0
    auto_block_events_in_window: int = 0
    active_blocked_ips: int = 0
    suspicious_ips: int = 0
    access_control_window_seconds: int = 60
    locked_users: int = 0
    inactive_users: int = 0
    deleted_users: int = 0


class AdminDashboardOverviewResponse(BaseModel):
    system: SystemResourceMetrics = Field(default_factory=SystemResourceMetrics)
    databases: list[DbHealthItem] = Field(default_factory=list)
    security: AdminSecurityAccountSummary = Field(default_factory=AdminSecurityAccountSummary)
