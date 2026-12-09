__all__ = [
    "SYSTEM_ADMIN_ROLE",
    "SYSTEM_ROLE_NAMES",
    "SYSTEM_USER_ROLE",
    "SYSTEM_WILDCARD_PERMISSION",
    "create_role",
    "delete_permission",
    "delete_role",
    "get_role_default_permissions",
    "list_permissions",
    "list_roles",
    "role_exists",
    "sync_rbac_defaults_and_permissions",
    "update_permission",
    "update_role",
    "validate_permission_codes",
]

# import modules
from collections import Counter
from datetime import datetime
from sqlalchemy import delete, or_, select, update
from strelka.authentications import get_declared_permissions
from strelka.databases import get_db_conn
from strelka.exceptions import (
    BadRequestError,
    ConflictError,
    NotFoundError,
)
from strelka.loggers import Logger
from models.rbac import Permissions, Roles
from models.users import Users
from schemas.rbac import (
    PermissionDeleteResponse,
    PermissionListResponse,
    PermissionResponse,
    PermissionSyncResponse,
    PermissionUpdateRequest,
    RoleCreateRequest,
    RoleDeleteResponse,
    RoleListResponse,
    RoleResponse,
    RoleUpdateRequest,
)
from . import get_storage_db
from .auth import auth_service

AUTH_LOGGER = Logger.loggers.get("auth")

SYSTEM_ADMIN_ROLE = "admin"
SYSTEM_USER_ROLE = "user"
SYSTEM_ROLE_NAMES = frozenset({SYSTEM_ADMIN_ROLE, SYSTEM_USER_ROLE})
SYSTEM_WILDCARD_PERMISSION = "*"


def _normalize_perm_list(raw: object) -> list[str]:
    if not isinstance(raw, (list, tuple, set)):
        return []
    return list(dict.fromkeys(str(p).strip() for p in raw if str(p).strip()))


def _to_role_response(role: Roles, *, user_count: int = 0) -> RoleResponse:
    return RoleResponse(
        id=str(role.id),
        name=str(role.name),
        description=str(getattr(role, "description", "") or ""),
        default_permissions=_normalize_perm_list(getattr(role, "default_permissions", None)),
        is_system=bool(getattr(role, "is_system", False) or role.name in SYSTEM_ROLE_NAMES),
        user_count=int(user_count),
        created_at=role.created_at,
        updated_at=role.updated_at,
    )


def _to_permission_response(
    perm: Permissions,
    *,
    role_count: int = 0,
    user_count: int = 0,
) -> PermissionResponse:
    is_system = bool(getattr(perm, "is_system", False) or perm.code == SYSTEM_WILDCARD_PERMISSION)
    return PermissionResponse(
        id=str(perm.id),
        code=str(perm.code),
        description=str(getattr(perm, "description", "") or ""),
        is_in_code=bool(getattr(perm, "is_in_code", True) or is_system),
        is_system=is_system,
        role_count=int(role_count),
        user_count=int(user_count),
        created_at=perm.created_at,
        updated_at=perm.updated_at,
    )


async def _validate_permission_codes_exist(storage_db, codes: list[str]) -> list[str]:
    normalized = _normalize_perm_list(codes)
    if not normalized:
        return []
    rows = await storage_db.select(select(Permissions.code).where(Permissions.code.in_(normalized)))
    existing_codes = {str(c) for c in rows}
    missing = [code for code in normalized if code not in existing_codes]
    if missing:
        raise BadRequestError(
            f"Unknown permission code(s): {', '.join(missing)}",
            code="INVALID_PERMISSION",
        )
    return normalized


async def sync_rbac_defaults_and_permissions(*, admin_id: str | None = None) -> PermissionSyncResponse:
    """
    Ensure system roles (`admin`, `user`) and system wildcard permission (`*`) exist,
    then synchronize all code-declared permissions (`get_declared_permissions()`) into
    the DB `Permissions` table:
    - Present in code (or `*`): upserted with `is_in_code=True`
    - Previously synced in DB but removed from code: marked `is_in_code=False`
    """
    if get_db_conn("storage") is None:
        if AUTH_LOGGER:
            AUTH_LOGGER.warning("Skipping RBAC startup sync: 'storage' database is not configured.")
        return PermissionSyncResponse(total=0, added_count=0, marked_in_code_count=0, marked_unused_count=0)

    storage_db = get_storage_db()
    declared_codes = set(get_declared_permissions())
    active_codes = declared_codes | {SYSTEM_WILDCARD_PERMISSION}

    added_count = 0
    marked_in_code_count = 0
    marked_unused_count = 0

    async with storage_db.transaction():
        # 1) Ensure built-in system roles (`admin`, `user`) exist
        role_rows = await storage_db.select(select(Roles).where(Roles.name.in_(list(SYSTEM_ROLE_NAMES))))
        roles_by_name = {str(r.name): r for r in role_rows}

        if SYSTEM_ADMIN_ROLE not in roles_by_name:
            await storage_db.insert(
                model_instance=Roles(
                    name=SYSTEM_ADMIN_ROLE,
                    description="System administrator",
                    default_permissions=[SYSTEM_WILDCARD_PERMISSION],
                    is_system=True,
                )
            )
        elif not bool(getattr(roles_by_name[SYSTEM_ADMIN_ROLE], "is_system", False)):
            await storage_db.update(
                update(Roles)
                .where(Roles.id == roles_by_name[SYSTEM_ADMIN_ROLE].id)
                .values(is_system=True)
            )

        if SYSTEM_USER_ROLE not in roles_by_name:
            await storage_db.insert(
                model_instance=Roles(
                    name=SYSTEM_USER_ROLE,
                    description="Default user",
                    default_permissions=[],
                    is_system=True,
                )
            )
        elif not bool(getattr(roles_by_name[SYSTEM_USER_ROLE], "is_system", False)):
            await storage_db.update(
                update(Roles)
                .where(Roles.id == roles_by_name[SYSTEM_USER_ROLE].id)
                .values(is_system=True)
            )

        # 2) Sync code-declared permissions + `*`
        perm_rows = await storage_db.select(select(Permissions))
        perms_by_code = {str(p.code): p for p in perm_rows}

        for code in sorted(active_codes):
            is_wildcard = code == SYSTEM_WILDCARD_PERMISSION
            existing = perms_by_code.get(code)
            if existing is None:
                await storage_db.insert(
                    model_instance=Permissions(
                        code=code,
                        description="All permissions (superuser wildcard)" if is_wildcard else "",
                        is_in_code=True,
                        is_system=is_wildcard,
                    )
                )
                added_count += 1
            else:
                updates: dict = {}
                if not bool(getattr(existing, "is_in_code", True)):
                    updates["is_in_code"] = True
                    marked_in_code_count += 1
                if is_wildcard and not bool(getattr(existing, "is_system", False)):
                    updates["is_system"] = True
                if updates:
                    await storage_db.update(
                        update(Permissions)
                        .where(Permissions.id == existing.id)
                        .values(**updates)
                    )

        for code, existing in perms_by_code.items():
            if code not in active_codes and not bool(getattr(existing, "is_system", False)):
                if bool(getattr(existing, "is_in_code", True)):
                    await storage_db.update(
                        update(Permissions)
                        .where(Permissions.id == existing.id)
                        .values(is_in_code=False)
                    )
                    marked_unused_count += 1

    total_rows = await storage_db.select(select(Permissions.id))
    total = len(total_rows)

    if AUTH_LOGGER:
        actor = f"admin '{admin_id}'" if admin_id else "startup"
        AUTH_LOGGER.info(
            f"RBAC permission sync via {actor}: total={total}, added={added_count}, "
            f"restored_in_code={marked_in_code_count}, marked_unused={marked_unused_count}"
        )

    return PermissionSyncResponse(
        total=total,
        added_count=added_count,
        marked_in_code_count=marked_in_code_count,
        marked_unused_count=marked_unused_count,
    )


async def get_role_default_permissions(role_name: str | None) -> list[str]:
    if not role_name or not role_name.strip():
        return []
    if get_db_conn("storage") is None:
        return []

    storage_db = get_storage_db()
    rows = await storage_db.select(
        select(Roles).where(Roles.name == role_name.strip())
    )
    if not rows:
        return []
    return _normalize_perm_list(getattr(rows[0], "default_permissions", None))


async def role_exists(role_name: str | None) -> bool:
    if not role_name or not role_name.strip():
        return False
    storage_db = get_storage_db()
    rows = await storage_db.select(select(Roles.id).where(Roles.name == role_name.strip()).limit(1))
    return bool(rows)


async def validate_permission_codes(codes: list[str]) -> list[str]:
    storage_db = get_storage_db()
    return await _validate_permission_codes_exist(storage_db, codes)


async def list_roles(*, search: str | None = None) -> RoleListResponse:
    storage_db = get_storage_db()
    stmt = select(Roles)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Roles.name.ilike(pattern),
                Roles.description.ilike(pattern),
            )
        )
    stmt = stmt.order_by(Roles.is_system.desc(), Roles.name.asc())
    roles = await storage_db.select(stmt)

    all_user_roles = await storage_db.select(select(Users.role))
    role_counts = Counter(str(r or SYSTEM_USER_ROLE) for r in all_user_roles)

    items = [_to_role_response(role, user_count=role_counts.get(str(role.name), 0)) for role in roles]
    return RoleListResponse(items=items, total=len(items))


async def _get_target_role(storage_db, role_id: str) -> Roles:
    rows = await storage_db.select(select(Roles).where(Roles.id == role_id))
    role = rows[0] if rows else None
    if role is None:
        raise NotFoundError(
            "Role not found.",
            code="ROLE_NOT_FOUND",
        )
    return role


async def create_role(payload: RoleCreateRequest, *, admin_id: str) -> RoleResponse:
    storage_db = get_storage_db()
    existing = await storage_db.select(select(Roles.id).where(Roles.name == payload.name).limit(1))
    if existing:
        raise ConflictError(
            f"Role '{payload.name}' already exists.",
            code="ROLE_ALREADY_EXISTS",
        )

    validated_perms = await _validate_permission_codes_exist(storage_db, payload.default_permissions)
    new_role = Roles(
        name=payload.name,
        description=payload.description,
        default_permissions=validated_perms,
        is_system=False,
    )
    await storage_db.insert(model_instance=new_role)

    if AUTH_LOGGER:
        AUTH_LOGGER.info(f"admin '{admin_id}' created role '{new_role.name}'")

    return _to_role_response(new_role, user_count=0)


async def update_role(role_id: str, payload: RoleUpdateRequest, *, admin_id: str) -> RoleResponse:
    storage_db = get_storage_db()
    role = await _get_target_role(storage_db, role_id)
    is_system = bool(getattr(role, "is_system", False) or role.name in SYSTEM_ROLE_NAMES)

    updates: dict = {}
    old_name = str(role.name)
    renamed_to: str | None = None

    if payload.name is not None and payload.name != old_name:
        if is_system:
            raise BadRequestError(
                "System role name cannot be modified.",
                code="SYSTEM_ROLE_PROTECTED",
            )
        dup = await storage_db.select(
            select(Roles.id).where(Roles.name == payload.name, Roles.id != role.id).limit(1)
        )
        if dup:
            raise ConflictError(
                f"Role '{payload.name}' already exists.",
                code="ROLE_ALREADY_EXISTS",
            )
        updates["name"] = payload.name
        renamed_to = payload.name

    if payload.description is not None:
        updates["description"] = payload.description

    if payload.default_permissions is not None:
        updates["default_permissions"] = await _validate_permission_codes_exist(
            storage_db, payload.default_permissions
        )

    if not updates:
        raise BadRequestError(
            "Provide at least one field to update.",
            code="NO_FIELDS_TO_UPDATE",
        )

    updates["updated_at"] = datetime.now()
    affected_user_ids: list[str] = []

    async with storage_db.transaction():
        await storage_db.update(
            update(Roles).where(Roles.id == role.id).values(**updates)
        )
        if renamed_to is not None:
            user_id_rows = await storage_db.select(select(Users.id).where(Users.role == old_name))
            affected_user_ids = [str(uid) for uid in user_id_rows]
            if affected_user_ids:
                await storage_db.update(
                    update(Users).where(Users.role == old_name).values(role=renamed_to)
                )

    for key, value in updates.items():
        setattr(role, key, value)

    if affected_user_ids:
        for uid in affected_user_ids:
            await auth_service.revoke_all_for_user(uid)

    current_name = str(role.name)
    user_rows = await storage_db.select(select(Users.id).where(Users.role == current_name))

    if AUTH_LOGGER:
        AUTH_LOGGER.info(f"admin '{admin_id}' updated role '{role.name}'")

    return _to_role_response(role, user_count=len(user_rows))


async def delete_role(role_id: str, *, admin_id: str) -> RoleDeleteResponse:
    storage_db = get_storage_db()
    role = await _get_target_role(storage_db, role_id)
    if bool(getattr(role, "is_system", False) or role.name in SYSTEM_ROLE_NAMES):
        raise BadRequestError(
            "System roles cannot be deleted.",
            code="SYSTEM_ROLE_PROTECTED",
        )

    role_name = str(role.name)
    affected_user_ids: list[str] = []

    async with storage_db.transaction():
        user_id_rows = await storage_db.select(select(Users.id).where(Users.role == role_name))
        affected_user_ids = [str(uid) for uid in user_id_rows]
        if affected_user_ids:
            await storage_db.update(
                update(Users).where(Users.role == role_name).values(role=SYSTEM_USER_ROLE)
            )
        await storage_db.delete(delete(Roles).where(Roles.id == role.id))

    for uid in affected_user_ids:
        await auth_service.revoke_all_for_user(uid)

    if AUTH_LOGGER:
        AUTH_LOGGER.info(
            f"admin '{admin_id}' deleted role '{role_name}' "
            f"(reassigned {len(affected_user_ids)} user(s) to '{SYSTEM_USER_ROLE}')"
        )

    return RoleDeleteResponse(
        deleted_id=str(role.id),
        deleted_name=role_name,
        reassigned_users_count=len(affected_user_ids),
    )


async def list_permissions(
    *,
    search: str | None = None,
    in_code_only: bool | None = None,
) -> PermissionListResponse:
    storage_db = get_storage_db()
    stmt = select(Permissions)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Permissions.code.ilike(pattern),
                Permissions.description.ilike(pattern),
            )
        )
    if in_code_only is not None:
        stmt = stmt.where(Permissions.is_in_code.is_(in_code_only))

    stmt = stmt.order_by(
        Permissions.is_system.desc(),
        Permissions.is_in_code.desc(),
        Permissions.code.asc(),
    )
    perms = await storage_db.select(stmt)

    all_role_perms = await storage_db.select(select(Roles.default_permissions))
    role_counts: Counter[str] = Counter()
    for raw_list in all_role_perms:
        for code in _normalize_perm_list(raw_list):
            role_counts[code] += 1

    all_user_perms = await storage_db.select(select(Users.permissions))
    user_counts: Counter[str] = Counter()
    for raw_list in all_user_perms:
        for code in _normalize_perm_list(raw_list):
            user_counts[code] += 1

    items = [
        _to_permission_response(
            perm,
            role_count=role_counts.get(str(perm.code), 0),
            user_count=user_counts.get(str(perm.code), 0),
        )
        for perm in perms
    ]
    return PermissionListResponse(items=items, total=len(items))


async def _get_target_permission(storage_db, permission_id: str) -> Permissions:
    rows = await storage_db.select(select(Permissions).where(Permissions.id == permission_id))
    perm = rows[0] if rows else None
    if perm is None:
        raise NotFoundError(
            "Permission not found.",
            code="PERMISSION_NOT_FOUND",
        )
    return perm


async def update_permission(
    permission_id: str,
    payload: PermissionUpdateRequest,
    *,
    admin_id: str,
) -> PermissionResponse:
    storage_db = get_storage_db()
    perm = await _get_target_permission(storage_db, permission_id)
    now = datetime.now()

    await storage_db.update(
        update(Permissions)
        .where(Permissions.id == perm.id)
        .values(description=payload.description, updated_at=now)
    )
    perm.description = payload.description
    perm.updated_at = now

    all_role_perms = await storage_db.select(select(Roles.default_permissions))
    role_count = sum(1 for raw_list in all_role_perms if perm.code in _normalize_perm_list(raw_list))
    all_user_perms = await storage_db.select(select(Users.permissions))
    user_count = sum(1 for raw_list in all_user_perms if perm.code in _normalize_perm_list(raw_list))

    if AUTH_LOGGER:
        AUTH_LOGGER.info(f"admin '{admin_id}' updated description for permission '{perm.code}'")

    return _to_permission_response(perm, role_count=role_count, user_count=user_count)


async def delete_permission(
    permission_id: str,
    *,
    admin_id: str,
) -> PermissionDeleteResponse:
    storage_db = get_storage_db()
    perm = await _get_target_permission(storage_db, permission_id)
    code = str(perm.code)

    if bool(getattr(perm, "is_system", False) or code == SYSTEM_WILDCARD_PERMISSION):
        raise BadRequestError(
            "System permissions cannot be deleted.",
            code="SYSTEM_PERMISSION_PROTECTED",
        )

    if bool(getattr(perm, "is_in_code", True)):
        raise BadRequestError(
            "Permissions currently declared in code cannot be deleted.",
            code="PERMISSION_IN_CODE",
        )

    affected_roles_count = 0
    affected_user_ids: list[str] = []

    async with storage_db.transaction():
        roles = await storage_db.select(select(Roles))
        for role in roles:
            current_perms = _normalize_perm_list(getattr(role, "default_permissions", None))
            if code in current_perms:
                filtered_perms = [p for p in current_perms if p != code]
                await storage_db.update(
                    update(Roles)
                    .where(Roles.id == role.id)
                    .values(default_permissions=filtered_perms, updated_at=datetime.now())
                )
                affected_roles_count += 1

        users = await storage_db.select(select(Users))
        for user in users:
            current_perms = _normalize_perm_list(getattr(user, "permissions", None))
            if code in current_perms:
                filtered_perms = [p for p in current_perms if p != code]
                await storage_db.update(
                    update(Users)
                    .where(Users.id == user.id)
                    .values(permissions=filtered_perms)
                )
                affected_user_ids.append(str(user.id))

        await storage_db.delete(delete(Permissions).where(Permissions.id == perm.id))

    for uid in affected_user_ids:
        await auth_service.revoke_all_for_user(uid)

    if AUTH_LOGGER:
        AUTH_LOGGER.info(
            f"admin '{admin_id}' deleted unused permission '{code}' "
            f"(cleaned from {affected_roles_count} role(s) and {len(affected_user_ids)} user(s))"
        )

    return PermissionDeleteResponse(
        deleted_id=str(perm.id),
        deleted_code=code,
        affected_roles_count=affected_roles_count,
        affected_users_count=len(affected_user_ids),
    )
