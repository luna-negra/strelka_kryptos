# import modules
from fastapi import Depends, Query, status
from strelka.authentications import require_admin
from strelka.middlewares.authentication import StrelkaAuthUsers
from schemas.rbac import (
    RoleCreateRequest,
    RoleDeleteResponse,
    RoleListResponse,
    RoleResponse,
    RoleUpdateRequest,
)
from services.rbac import (
    create_role as create_role_service,
    delete_role as delete_role_service,
    list_roles as list_roles_service,
    update_role as update_role_service,
)
from . import APIRouter

router = APIRouter(tags=["admin-roles"])


@router.get("", response_model=RoleListResponse, summary="역할 목록 조회")
async def list_roles(
    search: str | None = Query(default=None, description="Filter by role name or description"),
):
    return await list_roles_service(search=search)


@router.post(
    "",
    response_model=RoleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="역할 생성",
)
async def create_role(
    payload: RoleCreateRequest,
    current_admin: StrelkaAuthUsers = Depends(require_admin),
):
    return await create_role_service(payload, admin_id=current_admin.id)


@router.patch("/{role_id}", response_model=RoleResponse, summary="역할 수정")
async def update_role(
    role_id: str,
    payload: RoleUpdateRequest,
    current_admin: StrelkaAuthUsers = Depends(require_admin),
):
    return await update_role_service(role_id, payload, admin_id=current_admin.id)


@router.delete(
    "/{role_id}",
    response_model=RoleDeleteResponse,
    summary="역할 삭제 (소속 회원 'user' 역할 자동 전환 및 세션 만료)",
)
async def delete_role(
    role_id: str,
    current_admin: StrelkaAuthUsers = Depends(require_admin),
):
    return await delete_role_service(role_id, admin_id=current_admin.id)
