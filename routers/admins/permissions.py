# import modules
from fastapi import Depends, Query
from strelka.authentications import require_admin
from strelka.middlewares.authentication import StrelkaAuthUsers
from schemas.rbac import (
    PermissionDeleteResponse,
    PermissionListResponse,
    PermissionResponse,
    PermissionSyncResponse,
    PermissionUpdateRequest,
)
from services.rbac import (
    delete_permission as delete_permission_service,
    list_permissions as list_permissions_service,
    sync_rbac_defaults_and_permissions as sync_permissions_service,
    update_permission as update_permission_service,
)
from . import APIRouter

router = APIRouter(tags=["admin-permissions"])


@router.get("", response_model=PermissionListResponse, summary="권한 목록 조회")
async def list_permissions(
    search: str | None = Query(default=None, description="Filter by permission code or description"),
    in_code_only: bool | None = Query(default=None, description="Filter by whether declared in code"),
):
    return await list_permissions_service(search=search, in_code_only=in_code_only)


@router.post(
    "/sync",
    response_model=PermissionSyncResponse,
    summary="코드 선언 권한 DB 동기화",
    description="코드(require_permission, @admin_page, @service_page, register_permission)에 선언된 정적 권한을 DB와 동기화합니다.",
)
async def sync_permissions(
    current_admin: StrelkaAuthUsers = Depends(require_admin),
):
    return await sync_permissions_service(admin_id=current_admin.id)


@router.patch("/{permission_id}", response_model=PermissionResponse, summary="권한 설명 수정")
async def update_permission(
    permission_id: str,
    payload: PermissionUpdateRequest,
    current_admin: StrelkaAuthUsers = Depends(require_admin),
):
    return await update_permission_service(permission_id, payload, admin_id=current_admin.id)


@router.delete(
    "/{permission_id}",
    response_model=PermissionDeleteResponse,
    summary="미사용 권한 정리 (코드에서 제거된 권한 삭제 및 역할/회원 회수)",
)
async def delete_permission(
    permission_id: str,
    current_admin: StrelkaAuthUsers = Depends(require_admin),
):
    return await delete_permission_service(permission_id, admin_id=current_admin.id)
