__all__ = [
    "authorize_file_access",
    "build_content_disposition",
    "clear_file_scope_policies",
    "count_soft_deleted_files",
    "delete_file",
    "get_file_record",
    "list_files",
    "list_incoming_access_requests",
    "list_outgoing_access_requests",
    "open_file_download",
    "open_file_stream",
    "open_thumbnail_stream",
    "purge_deleted_files_batch",
    "register_file_scope_policy",
    "request_file_access",
    "review_file_access_request",
    "update_file_visibility",
    "upload_bytes",
    "upload_file_stream",
    "upload_starlette_file",
]

# import modules
import inspect
import re

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote
from sqlalchemy import delete, func, or_, select, update
from ulid import ULID
from strelka import get_api_base_prefix
from strelka.exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from strelka.loggers import Logger
from strelka.storages import (
    get_storage_backend,
    get_upload_settings,
    inspect_magic_bytes,
    is_pillow_available,
    parse_http_range,
    process_image_bytes,
    plan_upload_policy,
    validate_structured_text,
)
from strelka.storages.validators import INLINE_SCRIPT_RISK_EXTENSIONS
from models.files import FileAccessRequests, UploadedFiles
from models.users import Users
from schemas.files import (
    FileAccessRequestCreate,
    FileAccessRequestListResponse,
    FileAccessRequestResponse,
    FileAccessReviewRequest,
    FileVisibilityUpdateRequest,
    UploadedFileListResponse,
    UploadedFileResponse,
)
from . import get_db_conn, get_storage_db

try:
    import settings
except ImportError:
    settings = None

BUSINESS_LOGGER = Logger.loggers.get("business")

VALID_VISIBILITIES = frozenset({"public", "authenticated", "private", "scoped"})
VALID_ACCESS_LEVELS = frozenset({"read", "write"})

FileScopePolicyHook = Callable[[Any, UploadedFiles, str], Awaitable[bool] | bool]
_SCOPE_POLICY_HOOKS: list[FileScopePolicyHook] = []


def register_file_scope_policy(hook: FileScopePolicyHook) -> None:
    """
    Register a custom domain policy callback `(user, file_record, action) -> bool`
    used when evaluating `visibility == "scoped"` (`ref_type` / `ref_id`).
    """
    if hook not in _SCOPE_POLICY_HOOKS:
        _SCOPE_POLICY_HOOKS.append(hook)


def clear_file_scope_policies() -> None:
    _SCOPE_POLICY_HOOKS.clear()


def _has_permission(user: Any, *codes: str) -> bool:
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "role", None) == "admin":
        return True
    perms = set(getattr(user, "permissions", None) or [])
    if "*" in perms:
        return True
    return any(code in perms for code in codes)


def _is_authenticated_user(user: Any) -> bool:
    return user is not None and bool(getattr(user, "is_authenticated", False)) and bool(getattr(user, "id", None))


def _to_file_response(row: UploadedFiles) -> UploadedFileResponse:
    api_prefix = get_api_base_prefix()
    file_id = str(row.id)
    has_thumb = bool(getattr(row, "thumbnail_key", None))
    is_media = row.category in {"video", "image"} and not bool(row.is_executable)
    return UploadedFileResponse(
        id=file_id,
        uploader_id=str(row.uploader_id),
        category=str(row.category),
        storage_backend=str(row.storage_backend),
        original_name=str(row.original_name),
        mime_type=str(row.mime_type),
        extension=str(row.extension),
        size_bytes=int(row.size_bytes),
        sha256=str(row.sha256),
        visibility=str(row.visibility),  # type: ignore[arg-type]
        ref_type=row.ref_type,
        ref_id=row.ref_id,
        is_executable=bool(row.is_executable),
        has_thumbnail=has_thumb,
        download_url=f"{api_prefix}/files/{file_id}/download",
        stream_url=f"{api_prefix}/files/{file_id}/stream" if is_media else None,
        thumbnail_url=f"{api_prefix}/files/{file_id}/thumbnail" if (has_thumb or row.category == "image") else None,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def build_content_disposition(disposition: str, filename: str) -> str:
    cleaned = re.sub(r"[\r\n]+", " ", str(filename or "download")).strip() or "download"
    ascii_fallback = re.sub(r'[^A-Za-z0-9._ -]', "_", cleaned).replace('"', "'").strip() or "download"
    utf8_encoded = quote(cleaned, safe="")
    mode = "attachment" if disposition == "attachment" else "inline"
    return f'{mode}; filename="{ascii_fallback}"; filename*=UTF-8\'\'{utf8_encoded}'


async def _eval_scope_policies(user: Any, file_row: UploadedFiles, action: str) -> bool:
    for hook in _SCOPE_POLICY_HOOKS:
        res = hook(user, file_row, action)
        if inspect.isawaitable(res):
            res = await res
        if res:
            return True
    return False


async def authorize_file_access(
    storage_db,
    file_row: UploadedFiles,
    user: Any,
    *,
    action: str = "read",
) -> None:
    """
    Evaluate file access in 5-level priority order:
    1. Owner (`uploader_id == user.id`) or Admin / wildcard / `files:manage_all` (or `files:read_all` for read)
    2. `visibility == "public"` -> allow read; `visibility == "authenticated"` (signed-in) -> allow read
    3. Approved `FileAccessRequests` grant for this user (`write` implies both read and write)
    4. Domain scope hook (`visibility == "scoped"`, `ref_type`/`ref_id`)
    5. Deny with 401 (`AUTH_REQUIRED`) if anonymous or 403 (`FILE_ACCESS_DENIED`) if authenticated
    """
    action_norm = "write" if action == "write" else "read"
    is_authed = _is_authenticated_user(user)
    user_id = str(getattr(user, "id", "")) if is_authed else ""

    # 1. Owner or privileged admin/permission
    if is_authed:
        if str(file_row.uploader_id) == user_id:
            return
        if action_norm == "read" and _has_permission(user, "files:manage_all", "files:read_all"):
            return
        if action_norm == "write" and _has_permission(user, "files:manage_all"):
            return

    # 2. Public / Authenticated read visibility
    if action_norm == "read":
        if file_row.visibility == "public":
            return
        if file_row.visibility == "authenticated" and is_authed:
            return

    # 3. Approved individual grant in FileAccessRequests
    if is_authed:
        grants = await storage_db.select(
            select(FileAccessRequests).where(
                FileAccessRequests.file_id == str(file_row.id),
                FileAccessRequests.requester_id == user_id,
                FileAccessRequests.status == "approved",
            )
        )
        for grant in grants:
            if grant.permission == "write":
                return
            if action_norm == "read" and grant.permission == "read":
                return

    # 4. Domain scope policy hooks (teams, reservations, orders, etc.)
    if is_authed and file_row.visibility == "scoped":
        if await _eval_scope_policies(user, file_row, action_norm):
            return

    # 5. Deny
    if not is_authed:
        raise UnauthorizedError(
            "Authentication is required to access this file.",
            code="AUTH_REQUIRED",
        )
    raise ForbiddenError(
        "You do not have permission to access this file.",
        code="FILE_ACCESS_DENIED",
    )


async def _fetch_active_file_or_404(storage_db, file_id: str) -> UploadedFiles:
    rows = await storage_db.select(
        select(UploadedFiles).where(
            UploadedFiles.id == file_id,
            UploadedFiles.is_deleted.is_(False),
        )
    )
    if not rows:
        raise NotFoundError("File not found.", code="FILE_NOT_FOUND")
    return rows[0]


async def upload_file_stream(
    stream: AsyncIterator[bytes],
    *,
    filename: str,
    content_type: str | None = None,
    uploader_id: str,
    visibility: str = "private",
    ref_type: str | None = None,
    ref_id: str | None = None,
) -> UploadedFileResponse:
    """
    Unified chunk-streaming upload pipeline:
    - Enforces extension allow/block policy & non-executable isolation
    - Verifies magic bytes on the initial stream bytes before persisting the full payload
    - Caps streaming size per category/global limit
    - Runs in-memory syntax validation for structured text files <= `text_validation_max_bytes` (default 10MB)
    - Optionally strips EXIF / resizes / generates thumbnail for images via Pillow
    - Persists metadata in `UploadedFiles`
    """
    vis = str(visibility or "private").strip().lower()
    if vis not in VALID_VISIBILITIES:
        raise BadRequestError(
            f"Invalid visibility '{visibility}'.",
            code="INVALID_VISIBILITY",
        )

    cfg = get_upload_settings()
    plan = plan_upload_policy(filename, content_type, upload_cfg=cfg)
    backend = get_storage_backend(cfg["backend"])

    file_id = str(ULID())
    now = datetime.now()
    if cfg["date_partition"]:
        storage_key = f"{plan.subdir}/{now.strftime('%Y/%m')}/{file_id}.{plan.extension}"
        thumb_prefix = f"{plan.subdir}/{now.strftime('%Y/%m')}/thumbs"
    else:
        storage_key = f"{plan.subdir}/{file_id}.{plan.extension}"
        thumb_prefix = f"{plan.subdir}/thumbs"

    header_buf = bytearray()
    magic_checked = False
    text_buf = bytearray() if plan.requires_text_validation else None
    text_exceeded_validation_limit = False

    image_cfg = cfg["image_processing"]
    should_process_image = (
        plan.category == "image"
        and is_pillow_available()
        and bool(image_cfg.get("enabled", True))
    )
    image_buf = bytearray() if should_process_image else None

    async def _verified_chunks() -> AsyncIterator[bytes]:
        nonlocal magic_checked, text_exceeded_validation_limit
        async for chunk in stream:
            if not chunk:
                continue
            if len(header_buf) < 64:
                needed = 64 - len(header_buf)
                header_buf.extend(chunk[:needed])
                if len(header_buf) >= 16 and not magic_checked:
                    inspect_magic_bytes(
                        bytes(header_buf),
                        plan.extension,
                        allow_executables=bool(cfg["allow_executables"]),
                    )
                    magic_checked = True

            if text_buf is not None and not text_exceeded_validation_limit:
                if len(text_buf) + len(chunk) <= plan.text_validation_max_bytes:
                    text_buf.extend(chunk)
                else:
                    text_exceeded_validation_limit = True
                    text_buf.clear()

            if image_buf is not None:
                if len(image_buf) + len(chunk) <= plan.max_bytes:
                    image_buf.extend(chunk)

            yield chunk

        if not magic_checked:
            inspect_magic_bytes(
                bytes(header_buf),
                plan.extension,
                allow_executables=bool(cfg["allow_executables"]),
            )
            magic_checked = True

    obj_info = await backend.save_stream(
        storage_key,
        _verified_chunks(),
        content_type=plan.mime_type,
        max_bytes=plan.max_bytes,
    )

    thumbnail_key: str | None = None
    final_size = obj_info.size_bytes
    final_sha256 = obj_info.sha256
    final_mime = plan.mime_type
    final_ext = plan.extension

    try:
        if final_size <= 0:
            raise BadRequestError("Uploaded file is empty.", code="FILE_CONTENT_MISMATCH")

        if (
            plan.requires_text_validation
            and text_buf is not None
            and not text_exceeded_validation_limit
        ):
            validate_structured_text(bytes(text_buf), plan.extension)

        if should_process_image and image_buf is not None and len(image_buf) == final_size:
            img_res = process_image_bytes(
                bytes(image_buf),
                plan.extension,
                plan.mime_type,
                config=image_cfg,
            )
            if img_res.image_bytes != bytes(image_buf):
                updated_info = await backend.save_bytes(
                    storage_key,
                    img_res.image_bytes,
                    content_type=img_res.mime_type,
                )
                final_size = updated_info.size_bytes
                final_sha256 = updated_info.sha256
                final_mime = img_res.mime_type
                final_ext = img_res.extension

            if img_res.thumbnail_bytes and img_res.thumbnail_extension:
                thumbnail_key = f"{thumb_prefix}/{file_id}.{img_res.thumbnail_extension}"
                await backend.save_bytes(
                    thumbnail_key,
                    img_res.thumbnail_bytes,
                    content_type=img_res.thumbnail_mime_type,
                )

        storage_db = get_storage_db()
        clean_ref_type = str(ref_type).strip()[:64] if ref_type and str(ref_type).strip() else None
        clean_ref_id = str(ref_id).strip()[:64] if ref_id and str(ref_id).strip() else None

        record = UploadedFiles(
            id=file_id,
            uploader_id=str(uploader_id),
            category=plan.category,
            storage_backend=backend.backend_name,
            storage_key=storage_key,
            thumbnail_key=thumbnail_key,
            original_name=plan.original_name,
            mime_type=final_mime,
            extension=final_ext,
            size_bytes=final_size,
            sha256=final_sha256,
            visibility=vis,
            ref_type=clean_ref_type,
            ref_id=clean_ref_id,
            is_executable=plan.is_executable,
        )
        await storage_db.insert(record)
        return _to_file_response(record)
    except Exception:
        await backend.delete(storage_key)
        if thumbnail_key:
            await backend.delete(thumbnail_key)
        raise


async def upload_bytes(
    data: bytes,
    *,
    filename: str,
    content_type: str | None = None,
    uploader_id: str,
    visibility: str = "private",
    ref_type: str | None = None,
    ref_id: str | None = None,
) -> UploadedFileResponse:
    cfg = get_upload_settings()
    chunk_size = cfg["chunk_size"]

    async def _iter_bytes() -> AsyncIterator[bytes]:
        for offset in range(0, len(data), chunk_size):
            yield data[offset:offset + chunk_size]

    return await upload_file_stream(
        _iter_bytes(),
        filename=filename,
        content_type=content_type,
        uploader_id=uploader_id,
        visibility=visibility,
        ref_type=ref_type,
        ref_id=ref_id,
    )


async def upload_starlette_file(
    upload_file: Any,
    *,
    uploader_id: str,
    visibility: str = "private",
    ref_type: str | None = None,
    ref_id: str | None = None,
) -> UploadedFileResponse:
    cfg = get_upload_settings()
    chunk_size = cfg["chunk_size"]

    async def _iter_upload() -> AsyncIterator[bytes]:
        while True:
            chunk = await upload_file.read(chunk_size)
            if not chunk:
                break
            yield chunk

    return await upload_file_stream(
        _iter_upload(),
        filename=getattr(upload_file, "filename", None) or "unnamed",
        content_type=getattr(upload_file, "content_type", None),
        uploader_id=uploader_id,
        visibility=visibility,
        ref_type=ref_type,
        ref_id=ref_id,
    )


async def _user_accessible_file_ids(storage_db, user_id: str) -> set[str]:
    approved_rows = await storage_db.select(
        select(FileAccessRequests.file_id).where(
            FileAccessRequests.requester_id == user_id,
            FileAccessRequests.status == "approved",
        )
    )
    return {str(fid) for fid in approved_rows}


async def list_files(
    user: Any,
    *,
    scope: str = "accessible",
    category: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> UploadedFileListResponse:
    storage_db = get_storage_db()
    is_authed = _is_authenticated_user(user)
    user_id = str(getattr(user, "id", "")) if is_authed else ""
    is_privileged = is_authed and _has_permission(user, "files:manage_all", "files:read_all")

    stmt = select(UploadedFiles).where(UploadedFiles.is_deleted.is_(False))
    if category and category.strip().lower() != "all":
        stmt = stmt.where(UploadedFiles.category == category.strip().lower())

    if search and search.strip():
        kw = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                UploadedFiles.original_name.ilike(kw),
                UploadedFiles.id.ilike(kw),
                UploadedFiles.ref_id.ilike(kw),
            )
        )

    granted_ids: set[str] = set()
    scope_norm = str(scope or "accessible").strip().lower()
    if scope_norm == "mine":
        if not is_authed:
            return UploadedFileListResponse(items=[], total=0, page=page, page_size=page_size)
        stmt = stmt.where(UploadedFiles.uploader_id == user_id)
    elif scope_norm == "public":
        stmt = stmt.where(UploadedFiles.visibility == "public")
    elif scope_norm == "all":
        # Returns rows regardless of visibility in catalog view (actual download/stream still gated by 403)
        pass
    else:
        # "accessible"
        if not is_authed:
            stmt = stmt.where(UploadedFiles.visibility == "public")
        elif not is_privileged:
            granted_ids = await _user_accessible_file_ids(storage_db, user_id)
            conditions = [
                UploadedFiles.uploader_id == user_id,
                UploadedFiles.visibility.in_(["public", "authenticated"]),
            ]
            if granted_ids:
                conditions.append(UploadedFiles.id.in_(sorted(granted_ids)))
            # Note: scoped files evaluated lazily if policy hooks registered
            if _SCOPE_POLICY_HOOKS:
                conditions.append(UploadedFiles.visibility == "scoped")
            stmt = stmt.where(or_(*conditions))

    stmt = stmt.order_by(UploadedFiles.created_at.desc())
    rows = await storage_db.select(stmt)

    if scope_norm == "accessible" and is_authed and not is_privileged and _SCOPE_POLICY_HOOKS:
        filtered: list[UploadedFiles] = []
        for row in rows:
            if row.visibility == "scoped" and row.uploader_id != user_id:
                if await _eval_scope_policies(user, row, "read") or str(row.id) in granted_ids:
                    filtered.append(row)
            else:
                filtered.append(row)
        rows = filtered

    total = len(rows)
    safe_page = max(1, int(page))
    safe_size = max(1, min(100, int(page_size)))
    start = (safe_page - 1) * safe_size
    sliced = rows[start:start + safe_size]

    return UploadedFileListResponse(
        items=[_to_file_response(row) for row in sliced],
        total=total,
        page=safe_page,
        page_size=safe_size,
    )


async def get_file_record(file_id: str, user: Any, *, action: str = "read") -> UploadedFileResponse:
    storage_db = get_storage_db()
    row = await _fetch_active_file_or_404(storage_db, file_id)
    await authorize_file_access(storage_db, row, user, action=action)
    return _to_file_response(row)


@dataclass(frozen=True)
class FileStreamPayload:
    file: UploadedFiles
    status_code: int
    media_type: str
    headers: dict[str, str]
    stream: AsyncIterator[bytes] | None = None
    redirect_url: str | None = None


async def open_file_download(file_id: str, user: Any) -> FileStreamPayload:
    storage_db = get_storage_db()
    row = await _fetch_active_file_or_404(storage_db, file_id)
    await authorize_file_access(storage_db, row, user, action="read")

    cfg = get_upload_settings()
    backend = get_storage_backend(row.storage_backend)

    # Always force attachment + nosniff for download; never inline-execute HTML/JS/SVG/executables
    headers = {
        "Content-Disposition": build_content_disposition("attachment", row.original_name),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store" if row.visibility != "public" else "public, max-age=300",
    }

    presigned = await backend.get_presigned_url(
        row.storage_key,
        expires_in=int(cfg["s3"].get("presigned_ttl", 600) or 600),
        disposition="attachment",
        filename=row.original_name,
    )
    if presigned:
        return FileStreamPayload(
            file=row,
            status_code=307,
            media_type=row.mime_type,
            headers=headers,
            redirect_url=presigned,
        )

    size_bytes = await backend.get_size(row.storage_key)
    headers["Content-Length"] = str(size_bytes)
    headers["Accept-Ranges"] = "bytes"
    return FileStreamPayload(
        file=row,
        status_code=200,
        media_type=row.mime_type or "application/octet-stream",
        headers=headers,
        stream=backend.open_stream(row.storage_key, chunk_size=cfg["chunk_size"]),
    )


async def open_file_stream(
    file_id: str,
    user: Any,
    *,
    range_header: str | None = None,
) -> FileStreamPayload:
    storage_db = get_storage_db()
    row = await _fetch_active_file_or_404(storage_db, file_id)
    await authorize_file_access(storage_db, row, user, action="read")

    cfg = get_upload_settings()
    backend = get_storage_backend(row.storage_backend)

    force_attachment = bool(row.is_executable or row.extension.lower() in INLINE_SCRIPT_RISK_EXTENSIONS)
    disposition = "attachment" if force_attachment else "inline"
    headers = {
        "Content-Disposition": build_content_disposition(disposition, row.original_name),
        "X-Content-Type-Options": "nosniff",
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-store" if row.visibility != "public" else "public, max-age=300",
    }

    presigned = await backend.get_presigned_url(
        row.storage_key,
        expires_in=int(cfg["s3"].get("presigned_ttl", 600) or 600),
        disposition=disposition,
        filename=row.original_name,
    )
    if presigned:
        return FileStreamPayload(
            file=row,
            status_code=307,
            media_type=row.mime_type,
            headers=headers,
            redirect_url=presigned,
        )

    total_size = await backend.get_size(row.storage_key)
    if range_header:
        start, end = parse_http_range(range_header, total_size)
        content_length = (end - start) + 1
        headers["Content-Range"] = f"bytes {start}-{end}/{total_size}"
        headers["Content-Length"] = str(content_length)
        return FileStreamPayload(
            file=row,
            status_code=206,
            media_type=row.mime_type or "application/octet-stream",
            headers=headers,
            stream=backend.open_stream(
                row.storage_key,
                start=start,
                end=end,
                chunk_size=cfg["chunk_size"],
            ),
        )

    headers["Content-Length"] = str(total_size)
    return FileStreamPayload(
        file=row,
        status_code=200,
        media_type=row.mime_type or "application/octet-stream",
        headers=headers,
        stream=backend.open_stream(row.storage_key, chunk_size=cfg["chunk_size"]),
    )


async def open_thumbnail_stream(file_id: str, user: Any) -> FileStreamPayload:
    storage_db = get_storage_db()
    row = await _fetch_active_file_or_404(storage_db, file_id)
    await authorize_file_access(storage_db, row, user, action="read")

    if row.category != "image" and not row.thumbnail_key:
        raise NotFoundError("Thumbnail not available for this file.", code="FILE_NOT_FOUND")

    target_key = row.thumbnail_key or row.storage_key
    media_type = "image/webp" if (row.thumbnail_key and row.thumbnail_key.endswith(".webp")) else row.mime_type
    if row.thumbnail_key and row.thumbnail_key.endswith(".jpg"):
        media_type = "image/jpeg"

    cfg = get_upload_settings()
    backend = get_storage_backend(row.storage_backend)
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=300" if row.visibility != "public" else "public, max-age=600",
    }

    presigned = await backend.get_presigned_url(
        target_key,
        expires_in=int(cfg["s3"].get("presigned_ttl", 600) or 600),
        disposition="inline",
    )
    if presigned:
        return FileStreamPayload(
            file=row,
            status_code=307,
            media_type=media_type,
            headers=headers,
            redirect_url=presigned,
        )

    size_bytes = await backend.get_size(target_key)
    headers["Content-Length"] = str(size_bytes)
    return FileStreamPayload(
        file=row,
        status_code=200,
        media_type=media_type or "image/jpeg",
        headers=headers,
        stream=backend.open_stream(target_key, chunk_size=cfg["chunk_size"]),
    )


async def update_file_visibility(
    file_id: str,
    user: Any,
    payload: FileVisibilityUpdateRequest,
) -> UploadedFileResponse:
    storage_db = get_storage_db()
    row = await _fetch_active_file_or_404(storage_db, file_id)
    await authorize_file_access(storage_db, row, user, action="write")

    clean_ref_type = (
        str(payload.ref_type).strip()[:64]
        if payload.ref_type and str(payload.ref_type).strip()
        else None
    )
    clean_ref_id = (
        str(payload.ref_id).strip()[:64]
        if payload.ref_id and str(payload.ref_id).strip()
        else None
    )

    await storage_db.update(
        update(UploadedFiles)
        .where(UploadedFiles.id == file_id)
        .values(
            visibility=payload.visibility,
            ref_type=clean_ref_type,
            ref_id=clean_ref_id,
            updated_at=datetime.now(),
        )
    )
    updated = await _fetch_active_file_or_404(storage_db, file_id)
    return _to_file_response(updated)


async def delete_file(
    file_id: str,
    user: Any,
    *,
    hard: bool = False,
) -> dict[str, Any]:
    storage_db = get_storage_db()
    row = await _fetch_active_file_or_404(storage_db, file_id)
    await authorize_file_access(storage_db, row, user, action="write")

    if hard:
        backend = get_storage_backend(row.storage_backend)
        await backend.delete(row.storage_key)
        if row.thumbnail_key:
            await backend.delete(row.thumbnail_key)

    await storage_db.update(
        update(UploadedFiles)
        .where(UploadedFiles.id == file_id)
        .values(is_deleted=True, updated_at=datetime.now())
    )
    return {"id": file_id, "deleted": True, "hard": bool(hard)}


async def count_soft_deleted_files() -> int:
    storage_db = get_db_conn(alias="storage")
    if storage_db is None or getattr(storage_db, "conn", None) is None:
        return 0
    rows = await storage_db.select(
        select(func.count(UploadedFiles.id)).where(UploadedFiles.is_deleted.is_(True))
    )
    return int(rows[0]) if rows else 0


async def purge_deleted_files_batch(
    *,
    retention_seconds: int = 0,
    batch_size: int = 100,
) -> dict[str, Any]:
    """
    Permanently delete soft-deleted (`is_deleted=True`) upload files from both
    storage backend (binary + thumbnail) and database (`FileAccessRequests` + `UploadedFiles`).
    """
    storage_db = get_db_conn(alias="storage")
    if storage_db is None or getattr(storage_db, "conn", None) is None:
        return {
            "skipped": True,
            "reason": "storage_db_unavailable",
            "scanned": 0,
            "purged_files": 0,
            "purged_requests": 0,
            "deleted_storage_objects": 0,
            "errors": [],
        }

    stmt = select(UploadedFiles).where(UploadedFiles.is_deleted.is_(True))
    safe_retention = max(0, int(retention_seconds or 0))
    if safe_retention > 0:
        cutoff = datetime.now() - timedelta(seconds=safe_retention)
        stmt = stmt.where(UploadedFiles.updated_at <= cutoff)

    stmt = stmt.order_by(UploadedFiles.updated_at.asc()).limit(max(1, int(batch_size or 100)))
    rows = await storage_db.select(stmt)

    purged_files = 0
    purged_requests = 0
    deleted_storage_objects = 0
    errors: list[str] = []

    for row in rows:
        file_id = str(row.id)
        try:
            backend = get_storage_backend(row.storage_backend)
            if await backend.delete(row.storage_key):
                deleted_storage_objects += 1
            if row.thumbnail_key:
                if await backend.delete(row.thumbnail_key):
                    deleted_storage_objects += 1

            async with storage_db.transaction():
                req_del = await storage_db.delete(
                    delete(FileAccessRequests).where(FileAccessRequests.file_id == file_id)
                )
                file_del = await storage_db.delete(
                    delete(UploadedFiles).where(
                        UploadedFiles.id == file_id,
                        UploadedFiles.is_deleted.is_(True),
                    )
                )
            purged_requests += int(req_del or 0)
            purged_files += int(file_del or 0)
        except Exception as exc:
            err_detail = f"{file_id}: {type(exc).__name__}: {exc}"
            errors.append(err_detail)
            if BUSINESS_LOGGER:
                BUSINESS_LOGGER.error(f"failed to purge soft-deleted file '{file_id}': {exc}")

    if purged_files > 0 and BUSINESS_LOGGER:
        BUSINESS_LOGGER.info(
            f"purged {purged_files} soft-deleted file(s), "
            f"{purged_requests} access request(s), "
            f"{deleted_storage_objects} storage object(s)"
        )

    return {
        "skipped": False,
        "scanned": len(rows),
        "purged_files": purged_files,
        "purged_requests": purged_requests,
        "deleted_storage_objects": deleted_storage_objects,
        "errors": errors,
    }


async def request_file_access(
    file_id: str,
    requester_id: str,
    payload: FileAccessRequestCreate,
) -> FileAccessRequestResponse:
    storage_db = get_storage_db()
    file_row = await _fetch_active_file_or_404(storage_db, file_id)
    if str(file_row.uploader_id) == str(requester_id):
        raise BadRequestError(
            "You already own this file.",
            code="SELF_ACCESS_REQUEST_INVALID",
        )

    existing = await storage_db.select(
        select(FileAccessRequests).where(
            FileAccessRequests.file_id == file_id,
            FileAccessRequests.requester_id == str(requester_id),
            FileAccessRequests.status == "pending",
        )
    )
    if existing:
        raise ConflictError(
            "An access request for this file is already pending.",
            code="ACCESS_REQUEST_ALREADY_PENDING",
        )

    req_row = FileAccessRequests(
        file_id=file_id,
        requester_id=str(requester_id),
        permission=payload.permission,
        status="pending",
        request_note=str(payload.request_note or "").strip()[:500],
    )
    await storage_db.insert(req_row)

    users = await storage_db.select(select(Users).where(Users.id == str(requester_id)))
    requester_email = str(users[0].email) if users else ""

    return FileAccessRequestResponse(
        id=str(req_row.id),
        file_id=file_id,
        file_name=str(file_row.original_name),
        uploader_id=str(file_row.uploader_id),
        requester_id=str(req_row.requester_id),
        requester_email=requester_email,
        permission=req_row.permission,  # type: ignore[arg-type]
        status=req_row.status,  # type: ignore[arg-type]
        request_note=req_row.request_note,
        reviewer_id=req_row.reviewer_id,
        review_note=req_row.review_note,
        reviewed_at=req_row.reviewed_at,
        created_at=req_row.created_at,
        updated_at=req_row.updated_at,
    )


async def _enrich_access_requests(
    storage_db,
    rows: list[FileAccessRequests],
) -> FileAccessRequestListResponse:
    if not rows:
        return FileAccessRequestListResponse(items=[], total=0)

    file_ids = list({str(r.file_id) for r in rows})
    user_ids = list({str(r.requester_id) for r in rows})

    file_rows = await storage_db.select(select(UploadedFiles).where(UploadedFiles.id.in_(file_ids)))
    file_map = {str(f.id): f for f in file_rows}

    user_rows = await storage_db.select(select(Users).where(Users.id.in_(user_ids)))
    user_map = {str(u.id): u for u in user_rows}

    items: list[FileAccessRequestResponse] = []
    for r in rows:
        f_obj = file_map.get(str(r.file_id))
        u_obj = user_map.get(str(r.requester_id))
        items.append(
            FileAccessRequestResponse(
                id=str(r.id),
                file_id=str(r.file_id),
                file_name=str(f_obj.original_name) if f_obj else "",
                uploader_id=str(f_obj.uploader_id) if f_obj else "",
                requester_id=str(r.requester_id),
                requester_email=str(u_obj.email) if u_obj else "",
                permission=r.permission,  # type: ignore[arg-type]
                status=r.status,  # type: ignore[arg-type]
                request_note=str(r.request_note or ""),
                reviewer_id=r.reviewer_id,
                review_note=str(r.review_note or ""),
                reviewed_at=r.reviewed_at,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
        )
    return FileAccessRequestListResponse(items=items, total=len(items))


async def list_incoming_access_requests(
    owner_user: Any,
    *,
    status_filter: str | None = None,
) -> FileAccessRequestListResponse:
    storage_db = get_storage_db()
    if not _is_authenticated_user(owner_user):
        return FileAccessRequestListResponse(items=[], total=0)

    owner_id = str(owner_user.id)
    if _has_permission(owner_user, "files:manage_all"):
        file_stmt = select(UploadedFiles.id).where(UploadedFiles.is_deleted.is_(False))
    else:
        file_stmt = select(UploadedFiles.id).where(
            UploadedFiles.uploader_id == owner_id,
            UploadedFiles.is_deleted.is_(False),
        )
    owned_file_ids = [str(fid) for fid in await storage_db.select(file_stmt)]
    if not owned_file_ids:
        return FileAccessRequestListResponse(items=[], total=0)

    stmt = select(FileAccessRequests).where(FileAccessRequests.file_id.in_(owned_file_ids))
    if status_filter and status_filter in {"pending", "approved", "rejected"}:
        stmt = stmt.where(FileAccessRequests.status == status_filter)
    stmt = stmt.order_by(FileAccessRequests.created_at.desc())

    rows = await storage_db.select(stmt)
    return await _enrich_access_requests(storage_db, rows)


async def list_outgoing_access_requests(requester_id: str) -> FileAccessRequestListResponse:
    storage_db = get_storage_db()
    rows = await storage_db.select(
        select(FileAccessRequests)
        .where(FileAccessRequests.requester_id == str(requester_id))
        .order_by(FileAccessRequests.created_at.desc())
    )
    return await _enrich_access_requests(storage_db, rows)


async def review_file_access_request(
    request_id: str,
    reviewer_user: Any,
    payload: FileAccessReviewRequest,
) -> FileAccessRequestResponse:
    storage_db = get_storage_db()
    rows = await storage_db.select(
        select(FileAccessRequests).where(FileAccessRequests.id == request_id)
    )
    if not rows:
        raise NotFoundError("Access request not found.", code="ACCESS_REQUEST_NOT_FOUND")
    req_row = rows[0]

    file_row = await _fetch_active_file_or_404(storage_db, str(req_row.file_id))
    is_owner = _is_authenticated_user(reviewer_user) and str(file_row.uploader_id) == str(reviewer_user.id)
    is_admin = _has_permission(reviewer_user, "files:manage_all")
    if not (is_owner or is_admin):
        raise ForbiddenError(
            "Only the file owner or an administrator can review this access request.",
            code="FILE_ACCESS_DENIED",
        )

    new_status = "approved" if payload.approve else "rejected"
    new_perm = payload.permission or req_row.permission
    reviewed_at = datetime.now()
    review_note = str(payload.review_note or "").strip()[:500]

    await storage_db.update(
        update(FileAccessRequests)
        .where(FileAccessRequests.id == request_id)
        .values(
            status=new_status,
            permission=new_perm,
            reviewer_id=str(reviewer_user.id),
            review_note=review_note,
            reviewed_at=reviewed_at,
            updated_at=reviewed_at,
        )
    )

    refreshed = await storage_db.select(
        select(FileAccessRequests).where(FileAccessRequests.id == request_id)
    )
    enriched = await _enrich_access_requests(storage_db, refreshed)
    return enriched.items[0]
