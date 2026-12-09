# import modules
from datetime import datetime
from pydantic import BaseModel, Field
from typing import Any


class AuditLogResponse(BaseModel):
    id: str = Field(title="ID")
    request_id: str = Field(title="요청 ID")
    accessor: str = Field(title="접근자")
    accessor_id: str | None = Field(default=None, title="회원 ID")
    client_ip: str = Field(title="클라이언트 IP")
    user_agent: str = Field(default="", title="User-Agent")
    method: str = Field(title="메서드")
    path: str = Field(title="요청 경로")
    path_params: dict[str, Any] = Field(default_factory=dict, title="Path Params")
    query_params: list[Any] = Field(default_factory=list, title="Query Params")
    payload: dict[str, Any] = Field(default_factory=dict, title="Payload")
    status_code: int = Field(title="상태 코드")
    exec_time: float = Field(title="처리 시간(ms)")
    created_at: datetime = Field(title="기록 일시")


class AuditKpiMetric(BaseModel):
    key: str
    label_key: str | None = None
    label: str
    value: str
    color: str = "text-slate-900"
    subtitle: str | None = None
    filter_patch: dict[str, Any] | None = None


class AuditLogListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[AuditLogResponse]
    kpis: list[AuditKpiMetric] = Field(default_factory=list)
