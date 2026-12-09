# import modules
from fastapi import Depends, File, Form, Query, Request, UploadFile, status
from fastapi.responses import RedirectResponse, StreamingResponse
from strelka.authentications import (
    get_current_user,
    register_permission,
    require_authenticated,
)
from strelka.middlewares.authentication import StrelkaAuthUsers
from schemas.files import (
    FileAccessRequestCreate,
    FileAccessRequestListResponse,
    FileAccessRequestResponse,
    FileAccessReviewRequest,
    FileVisibility,
    FileVisibilityUpdateRequest,
    UploadedFileListResponse,
    UploadedFileResponse,
)
from services.files import (
    delete_file as delete_file_service,
    get_file_record as get_file_record_service,
    list_files as list_files_service,
    list_incoming_access_requests as list_incoming_access_requests_service,
    list_outgoing_access_requests as list_outgoing_access_requests_service,
    open_file_download as open_file_download_service,
    open_file_stream as open_file_stream_service,
    open_thumbnail_stream as open_thumbnail_stream_service,
    request_file_access as request_file_access_service,
    review_file_access_request as review_file_access_request_service,
    update_file_visibility as update_file_visibility_service,
    upload_starlette_file as upload_starlette_file_service,
)
from . import APIRouter

router = APIRouter(tags=["files"])

register_permission("files:read_all")
register_permission("files:manage_all")


@router.post("/upload", response_model=UploadedFileResponse, status_code=status.HTTP_201_CREATED)
async def upload_file(
    file: UploadFile = File(...),
    visibility: FileVisibility = Form("private"),
    ref_type: str | None = Form(None),
    ref_id: str | None = Form(None),
    current_user: StrelkaAuthUsers = Depends(require_authenticated),
):
    return await upload_starlette_file_service(
        file,
        uploader_id=current_user.id,
        visibility=visibility,
        ref_type=ref_type,
        ref_id=ref_id,
    )


@router.get("", response_model=UploadedFileListResponse)
async def list_files(
    scope: str = Query("accessible", description="accessible | mine | public | all"),
    category: str | None = Query(None, description="image | video | document | other | all"),
    search: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: StrelkaAuthUsers | None = Depends(get_current_user),
):
    return await list_files_service(
        current_user,
        scope=scope,
        category=category,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.get("/requests/incoming", response_model=FileAccessRequestListResponse)
async def list_incoming_requests(
    status_filter: str | None = Query(None, description="pending | approved | rejected"),
    current_user: StrelkaAuthUsers = Depends(require_authenticated),
):
    return await list_incoming_access_requests_service(current_user, status_filter=status_filter)


@router.get("/requests/outgoing", response_model=FileAccessRequestListResponse)
async def list_outgoing_requests(
    current_user: StrelkaAuthUsers = Depends(require_authenticated),
):
    return await list_outgoing_access_requests_service(current_user.id)


@router.get("/{file_id}", response_model=UploadedFileResponse)
async def get_file_metadata(
    file_id: str,
    current_user: StrelkaAuthUsers | None = Depends(get_current_user),
):
    return await get_file_record_service(file_id, current_user, action="read")


@router.get("/{file_id}/download")
async def download_file(
    file_id: str,
    current_user: StrelkaAuthUsers | None = Depends(get_current_user),
):
    payload = await open_file_download_service(file_id, current_user)
    if payload.redirect_url:
        return RedirectResponse(url=payload.redirect_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    return StreamingResponse(
        payload.stream,
        status_code=payload.status_code,
        media_type=payload.media_type,
        headers=payload.headers,
    )


@router.get("/{file_id}/stream")
async def stream_file(
    file_id: str,
    request: Request,
    current_user: StrelkaAuthUsers | None = Depends(get_current_user),
):
    range_header = request.headers.get("range")
    payload = await open_file_stream_service(file_id, current_user, range_header=range_header)
    if payload.redirect_url:
        return RedirectResponse(url=payload.redirect_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    return StreamingResponse(
        payload.stream,
        status_code=payload.status_code,
        media_type=payload.media_type,
        headers=payload.headers,
    )


@router.get("/{file_id}/thumbnail")
async def get_file_thumbnail(
    file_id: str,
    current_user: StrelkaAuthUsers | None = Depends(get_current_user),
):
    payload = await open_thumbnail_stream_service(file_id, current_user)
    if payload.redirect_url:
        return RedirectResponse(url=payload.redirect_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    return StreamingResponse(
        payload.stream,
        status_code=payload.status_code,
        media_type=payload.media_type,
        headers=payload.headers,
    )


@router.patch("/{file_id}/visibility", response_model=UploadedFileResponse)
async def update_visibility(
    file_id: str,
    payload: FileVisibilityUpdateRequest,
    current_user: StrelkaAuthUsers = Depends(require_authenticated),
):
    return await update_file_visibility_service(file_id, current_user, payload)


@router.delete("/{file_id}")
async def delete_file(
    file_id: str,
    hard: bool = Query(False),
    current_user: StrelkaAuthUsers = Depends(require_authenticated),
):
    return await delete_file_service(file_id, current_user, hard=hard)


@router.post("/{file_id}/access-requests", response_model=FileAccessRequestResponse, status_code=status.HTTP_201_CREATED)
async def create_access_request(
    file_id: str,
    payload: FileAccessRequestCreate,
    current_user: StrelkaAuthUsers = Depends(require_authenticated),
):
    return await request_file_access_service(file_id, current_user.id, payload)


@router.post("/access-requests/{request_id}/review", response_model=FileAccessRequestResponse)
async def review_access_request(
    request_id: str,
    payload: FileAccessReviewRequest,
    current_user: StrelkaAuthUsers = Depends(require_authenticated),
):
    return await review_file_access_request_service(request_id, current_user, payload)
