Strelka Framework — AI API Reference (AI_API_CONTEXT.md)

    용도: Strelka 코어 내장 Admin API(strelka.routers.admins — site-packages/strelka 내부)와 스캐폴딩 스타터 API(--with-auth, --with-files)의 정확한 경로, 권한, 요청/응답 스키마를 AI 에이전트가 참조하기 위한 압축 API 스펙입니다. 프런트엔드 분리(--api-only + React/Next.js) 또는 기존 API 연동 시 AI_CONTEXT.md와 함께 사용하세요.

1. 공통 규약 (Base URL · 인증 · 에러 응답)

    Base URL Prefix:

        Service API: {API_PREFIX} (기본 settings.API = {"prefix": "/api", "version": "v1"} -> /api/v1)

        Admin API: {API_PREFIX}/admins (기본 /api/v1/admins, 전역 Depends(require_admin) 적용)

    인증 방식:

        Bearer Opaque Token (분리된 프런트엔드 / 외부 API 클라이언트):
        POST /api/v1/auth/signin 으로 access_token 발급 후 요청 헤더에 Authorization: Bearer <access_token> 전달. (앱 AUTH["two_factor_enabled"] = True이고 해당 사용자가 2FA를 켠 경우 TwoFactorChallengeResponse를 반환하며, POST /api/v1/auth/2fa/verify로 6자리 TOTP 코드를 검증해야 토큰 발급)

        Cookie Session (동일 오리진 SPA / NiceGUI):
        POST /api/v1/auth/session/signin 호출 시 SessionMiddleware 쿠키(strelka_session, HTTP-only) 자동 설정. (2FA 활성 사용자는 TwoFactorChallengeResponse 수신 후 POST /api/v1/auth/session/2fa/verify 완료 시 쿠키 설정)

        분리된 프런트엔드 오리진 허용: settings.py에서 CORS = {"enabled": True, "allow_origins": ["https://..."], "allow_credentials": True} 설정.

    공통 에러 응답 (ServiceError):

        HTTP 400 / 401 / 403 / 404 / 409 / 429 / 503: {"detail": "<message>", "code": "<ERROR_CODE>"}

        FastAPI 입력 검증 실패 (422): {"detail": [{"loc": [...], "msg": "...", "type": "..."}]}

    OpenAPI / 문서 엔드포인트:

        Service Swagger/ReDoc/JSON: /api/v1/docs, /api/v1/redoc, /api/v1/openapi.json

        Admin Swagger/ReDoc/JSON (require_admin): /api/v1/admins/docs, /api/v1/admins/redoc, /api/v1/admins/openapi.json

        --api-only 헬스체크: GET /api/v1/health -> {"status": "ok", "databases": [...]}

        NiceGUI 내부 GET 브리지 (include_in_schema=False): /_strelka/auth/callback?ticket=..., /_strelka/auth/signout?next=..., /_strelka/i18n/set?lang=...&next=...

2. 코어 내장 Admin API (strelka.routers.admins)

    main.py의 register_builtin_admin_routers()가 자동 마운트합니다. 프로젝트 routers/admins/<key>.py를 생성하면 해당 prefix가 사용자 라우터로 오버라이드되며, settings.ADMIN_ROUTERS["exclude"]로 비활성화할 수 있습니다. (모두 require_admin 전제)

2.1 Tasks (/api/v1/admins/tasks, key: "tasks")
Method	Path	Auth / Perm	Request / Query	Response Schema & 주요 필드
GET	/status	require_admin	history_limit: int = 20 (1..100)	TaskStatusSnapshotResponse: {enabled, running, worker_concurrency, max_queue_size, queue_size, cleanup_config, pending_deleted_files, registered_tasks, jobs, recent_runs}
GET	/jobs	require_admin	-	list[ScheduledJobResponse]: [{name, description, interval_seconds, enabled, running, run_count, error_count, last_run_at, next_run_at, last_duration_ms, last_status, last_result, last_result_summary, last_error}]
POST	/jobs/{job_name}/run	require_admin	-	TaskRunRecordResponse: {id, name, trigger, status, queued_at, started_at, finished_at, duration_ms, result_summary, error}
POST	/jobs/{job_name}/toggle	require_admin	JSON {enabled: bool}	ScheduledJobResponse
PATCH	/jobs/{job_name}/interval	require_admin	JSON {interval_seconds: float >= 1.0}	ScheduledJobResponse
GET	/background	require_admin	-	list[RegisteredTaskResponse]: [{name, description, is_async, can_trigger_without_args}]
POST	/background/{task_name}/enqueue	require_admin	JSON {args?: any[], kwargs?: dict}	TaskRunRecordResponse
2.2 Backups (/api/v1/admins/backups, key: "backups")
Method	Path	Auth / Perm	Request / Query	Response Schema & 주요 필드
GET	/status	admin.backups.manage	history_limit: int = 20 (1..50)	BackupStatusResponse: {enabled, interval_seconds, compress, local_directory, preflight: BackupPreflightResponse, scheduler_job, recent_runs: list[BackupRunRecordResponse]}
POST	/preflight	admin.backups.manage	-	BackupPreflightResponse: {enabled, ready, targets, binaries, encryption_enabled, encryption_algorithm, encryption_key_configured, destinations, warnings, errors}
POST	/run	admin.backups.manage	Optional JSON {aliases?: str[] | null}	TaskRunRecordResponse (에러 코드: BACKUP_DISABLED, BACKUP_TARGET_NOT_FOUND)
2.3 System Logs (/api/v1/admins/system_logs, key: "system_logs")
Method	Path	Auth / Perm	Request / Query	Response Schema & 주요 필드
GET	""	admin.system_logs.view	channel? (system|db|task|mail|middleware|auth|audit|api|business), level?, search?, limit=100 (1..500), offset=0	SystemLogListResponse: {items: list[SystemLogEntryResponse], total, limit, offset, buffer_count, buffer_capacity, channels, counts_by_level, counts_by_channel}
POST	/clear	admin.system_logs.manage	Query channel?	SystemLogClearResponse: {cleared: int, channel: str | null}
2.4 Access Control (/api/v1/admins/access_control, key: "access_control")
Method	Path	Auth / Perm	Request / Query	Response Schema & 주요 필드
GET	""	admin.access_control.view	search?, source="all"|"auto"|"manual"	AccessControlOverviewResponse: {cache_connected, cache_error, kpis: {total_blocked, auto_blocked, manual_blocked, suspicious_count}, policy: AccessControlPolicyResponse, items: list[BlockedIpItemResponse], total}
POST	/blocks	admin.access_control.manage	JSON {ip: str (IP/CIDR), duration_seconds: int = 900 (60..2592000), reason?: str}	BlockedIpItemResponse: {ip, is_cidr, source, reason, blocked_at, expires_at, ttl_seconds, created_by}
DELETE	/blocks/{ip:path}	admin.access_control.manage	Path ip	AccessControlUnblockResponse: {ip, unblocked: bool}
PUT	/policy	admin.access_control.manage	JSON {auto_block_enabled?, window_seconds? (10..86400), error_threshold? (1..10000), block_duration_seconds? (60..2592000), watch_status_codes?: int[], anonymous_only?, admin_allowed_ips?: str[]}	AccessControlPolicyResponse (주의: admin_allowed_ips가 비어 있지 않으면 요청자 self_ip 포함 필수)
DELETE	/policy	admin.access_control.manage	Query scope="all"|"auto_block"|"admin_allowed_ips"	AccessControlPolicyResponse
2.5 Maintenance (/api/v1/admins/maintenance, key: "maintenance")
Method	Path	Auth / Perm	Request / Query	Response Schema & 주요 필드
GET	/healthcheck	require_admin	-	{result: "OK"|"DEGRADED", msg: str, system: {cpu_percent, cpu_cores, memory_used_mb, memory_total_mb, memory_percent, ...}, databases: [{alias, db_type, mode, connected, latency_ms, error}]}
3. Auth / RBAC / Users 스타터 API (--with-auth 또는 strelka init_auth)
3.1 Auth (/api/v1/auth)
Method	Path	Auth	Request Body	Response Schema & 주요 필드
POST	/signin	Public	{email: EmailStr, password: str}	TokenResponse ({access_token, token_type: "bearer", expires_in}) 또는 TwoFactorChallengeResponse ({requires_two_factor: true, two_factor_method: "totp", challenge_token, expires_in, message})
POST	/2fa/verify	Public	{challenge_token: str (>=16), code: str (6..12)}	TokenResponse
POST	/session/signin	Public	{email: EmailStr, password: str}	SessionSigninResponse ({authenticated: true, user: {id, accessor, role, permissions}} + 쿠키 설정) 또는 TwoFactorChallengeResponse
POST	/session/2fa/verify	Public	{challenge_token: str (>=16), code: str (6..12)}	SessionSigninResponse + 세션 쿠키 설정
POST	/2fa/reset/request	Public	{challenge_token} 또는 {email: EmailStr, password: str} (인증 앱 분실 시 자격 증명 필수)	ActionStatusResponse: {success: true, message: str} (일회용 해제 링크 메일 발송, NiceGUI /disable-2fa?token=...)
POST	/2fa/reset/confirm	Public	{token: str (>=16)}	ActionStatusResponse (2FA 해제, 시크릿 삭제, 전 세션/토큰 폐기, 알림 메일 발송)
POST	/signout	Optional Auth	-	{signed_out: true, revoked: bool} (Bearer & 세션 쿠키 폐기)
POST	/signout-all	require_authenticated	-	{signed_out_all: true, revoked_count: int}
GET	/me	require_authenticated	-	AuthUserResponse: {id: str, accessor: str, role: str, permissions: str[]}
3.2 Users Self-Service (/api/v1/users)
Method	Path	Auth	Request Body	Response Schema & 주요 필드
POST	/signup	Public	{email: EmailStr, password: str, nickname: str (1..32)}	201 SignupResponse: {id, accessor, is_active, verification_required, message} (항상 role="user"로 생성)
POST	/verify-email	Public	{email: EmailStr, code: str (4..16)}	VerificationActionResponse: {verified: bool, message: str}
POST	/resend-verification	Public	{email: EmailStr}	VerificationActionResponse: {verified: bool, message: str}
GET	/me	require_authenticated	-	UserProfileResponse: {id, email, nickname, role, permissions, is_active, two_factor_enabled, two_factor_enabled_at, last_access_dt, created_at}
PATCH	/me	require_authenticated	{nickname?}	UserProfileResponse
POST	/2fa/setup	require_authenticated	{password: str}	TwoFactorSetupResponse: {secret, otpauth_uri, qr_data_uri, expires_in} (AUTH["two_factor_enabled"]=True 필요)
POST	/2fa/confirm	require_authenticated	{code: str (6..12)}	UserProfileResponse (TOTP 검증 후 DB에 암호화 시크릿 저장 및 two_factor_enabled=True)
POST	/2fa/disable	require_authenticated	{password: str, code: str (6..12)}	ActionStatusResponse (2FA 해제, 시크릿 삭제, 전 기기 세션/토큰 폐기 및 알림 메일)
POST	/change-password	require_authenticated	{current_password: str, new_password: str}	ActionStatusResponse: {success: true, message: str} (세션 쿠키 만료)
POST	/password-reset/request	Public	{email: EmailStr}	ActionStatusResponse
POST	/password-reset/confirm	Public	{token: str (>=16), new_password: str}	ActionStatusResponse
POST	/withdraw	require_authenticated	{password: str}	ActionStatusResponse (Soft delete & 로그아웃)
POST	/recover/request	Public	{email: EmailStr}	ActionStatusResponse
POST	/recover/confirm	Public	{token: str (>=16), new_password: str}	ActionStatusResponse
3.3 Admin Users (/api/v1/admins/users, require_admin)
Method	Path	Request / Query	Response Schema & 주요 필드
GET	""	search?, role?, is_active?: bool, is_deleted?: bool, limit=20 (1..100), offset=0	AdminUserListResponse: {items: list[AdminUserResponse], total, limit, offset} (AdminUserResponse = UserProfileResponse + {failed_access, max_fail, is_deleted})
GET	/kpis	-	AdminUserKpisResponse: {total, inactive, deleted}
POST	/bulk-action	JSON {action: "activate"|"deactivate"|"delete"|"recover", user_ids: str[] (1..200)}	AdminUserBulkActionResponse: {action, requested_count, updated_count, skipped_count, updated_ids, skipped_items: [{user_id, reason}]}
GET	/{user_id}	-	AdminUserResponse
PATCH	/{user_id}/permissions	JSON {role?: str, permissions?: str[]}	AdminUserResponse (기존 토큰 일괄 폐기)
PATCH	/{user_id}/status	JSON {is_active: bool, reset_failed_access: bool = true}	AdminUserResponse
DELETE	/{user_id}	-	AdminUserResponse (Soft delete + 토큰 폐기)
POST	/{user_id}/recover	-	AdminUserResponse (삭제 해제만 수행, is_active=False 유지)
POST	/{user_id}/disable-2fa	-	AdminUserResponse (강제 2FA 해제, 시크릿 삭제, 전 토큰/세션 폐기 및 알림 메일)
POST	/{user_id}/revoke-tokens	-	AdminRevokeTokensResponse: {user_id, revoked_count}
3.4 Admin Roles & Permissions (/api/v1/admins/roles, /api/v1/admins/permissions, require_admin)
Method	Path	Request / Query	Response Schema & 주요 필드
GET	/roles	search?	RoleListResponse: {items: [{id, name, description, default_permissions, is_system, user_count, created_at, updated_at}], total}
POST	/roles	JSON {name: str (^[a-zA-Z0-9][a-zA-Z0-9_-]*$), description="", default_permissions=[]}	201 RoleResponse
PATCH	/roles/{role_id}	JSON {name?, description?, default_permissions?}	RoleResponse
DELETE	/roles/{role_id}	-	RoleDeleteResponse: {deleted_id, deleted_name, reassigned_users_count}
GET	/permissions	search?, in_code_only?: bool	PermissionListResponse: {items: [{id, code, description, is_in_code, is_system, role_count, user_count, created_at, updated_at}], total}
POST	/permissions/sync	-	PermissionSyncResponse: {total, added_count, marked_in_code_count, marked_unused_count}
PATCH	/permissions/{permission_id}	JSON {description: str}	PermissionResponse
DELETE	/permissions/{permission_id}	-	PermissionDeleteResponse: {deleted_id, deleted_code, affected_roles_count, affected_users_count}
4. Files 스타터 API (--with-files, /api/v1/files)

    코드 선언 권한: files:read_all, files:manage_all. S3 백엔드(UPLOAD.backend = "s3")일 경우 다운로드/스트리밍/썸네일은 307 Temporary Redirect(Presigned URL)를 반환할 수 있습니다.

Method	Path	Auth	Request / Query	Response Schema & 주요 필드
POST	/upload	require_authenticated	multipart/form-data: file (UploadFile), visibility="private"|"public"|"authenticated"|"scoped", ref_type?, ref_id?	201 UploadedFileResponse: {id, uploader_id, category, storage_backend, original_name, mime_type, extension, size_bytes, sha256, visibility, ref_type, ref_id, is_executable, has_thumbnail, download_url, stream_url, thumbnail_url, created_at, updated_at}
GET	""	Optional Auth	scope="accessible"|"mine"|"public"|"all", category?, search?, page=1, page_size=20 (1..100)	UploadedFileListResponse: {items: list[UploadedFileResponse], total, page, page_size}
GET	/requests/incoming	require_authenticated	status_filter?="pending"|"approved"|"rejected"	FileAccessRequestListResponse: {items: list[FileAccessRequestResponse], total}
GET	/requests/outgoing	require_authenticated	-	FileAccessRequestListResponse
GET	/{file_id}	Optional Auth	-	UploadedFileResponse
GET	/{file_id}/download	Optional Auth	-	StreamingResponse (attachment) 또는 S3 307
GET	/{file_id}/stream	Optional Auth	Header Range: bytes=... 지원	StreamingResponse (200/206) 또는 S3 307
GET	/{file_id}/thumbnail	Optional Auth	-	StreamingResponse (이미지 썸네일) 또는 S3 307
PATCH	/{file_id}/visibility	require_authenticated	JSON {visibility, ref_type?, ref_id?}	UploadedFileResponse
DELETE	/{file_id}	require_authenticated	hard: bool = false	삭제 결과 JSON
POST	/{file_id}/access-requests	require_authenticated	JSON {permission: "read"|"write" = "read", request_note?: str}	201 FileAccessRequestResponse
POST	/access-requests/{request_id}/review	require_authenticated	JSON {approve: bool, permission?: "read"|"write", review_note?: str}