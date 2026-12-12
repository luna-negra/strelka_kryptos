# import modules
import os

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv(*_args, **_kwargs) -> bool:
        return False

load_dotenv()

# NOTE:
# - Framework defaults live in `strelka.conf.defaults` and are automatically deep-merged at runtime.
# - You only need to keep keys active here when overriding defaults for this project/environment.
# - Run `strelka config list` for available keys and `strelka config get` for merged values (secrets masked).

# [ SECURITY ]
# Secret key used for SessionMiddleware cookie signing and security features.
# - In production, set SECRET_KEY in your .env file or environment variables.
# - `project` scaffolding generates a random dev key in `.env` automatically.
#   ex) python -c "import secrets; print(secrets.token_urlsafe(32))"
SECRET_KEY: str = os.getenv("SECRET_KEY", "")

# [ APPLICATION ]
# Application display name shown in service header, browser tab, API docs, and "{APP_NAME} Admin" sidebar.
APP_NAME: str = "Kryptos"

# [ API ]
# Settings for REST API versioning and URL prefix.
# - prefix: base API prefix (default: "/api")
# - version: API version segment (update to "v2", etc. when bumping API version)
API: dict = {
    "prefix": "/api",
    "version": "v1",
}

# [ NICEGUI ]
# Set enabled=False for pure REST API servers that do not mount NiceGUI pages.
NICEGUI: dict = {
    "enabled": True,
    # "title": None,  # Optional browser tab title override (defaults to APP_NAME)
}

# [ DATABASES ]
# Settings for connecting databases before starting the web server.
# Supported DBMS types:
# - PostgreSQL ("postgresql")
# - MySQL      ("mysql")
# - SQLite     ("sqlite")
# - MongoDB    ("mongodb")
# - Redis      ("redis")
#
# Keys must be one of "storage", "audit", and "cache":
# - storage: primary database for business data, users, roles, and permissions
# - audit  : storage for HTTP audit logs (MongoDB)
# - cache  : cache database for opaque API tokens, web sessions, OTP/reset tokens (Redis)
#
# Standard connection fields:
# - db_type    : DBMS type ("postgresql" | "mysql" | "sqlite" | "mongodb" | "redis")
# - host       : IP address or hostname
# - port       : port number
# - username   : database username (if required)
# - password   : database password (if required)
# - db_name    : RDBMS database name / MongoDB database name / SQLite file path
# - auth_source: MongoDB authentication DB (e.g., "admin")
#
# Optional HA / Cluster / Failover keys (all optional, backward compatible):
# - url / uri                  : full DSN/URI override (e.g., "mongodb+srv://...", "postgresql+asyncpg://...")
# - hosts                      : list of "host:port" entries for Active-Standby / Replica Set / Cluster
#                                (PostgreSQL defaults target_session_attrs="read-write" when multiple hosts exist)
# - target_session_attrs       : PostgreSQL multi-host session preference (e.g., "read-write")
# - pool_pre_ping / pool_recycle / pool_size / max_overflow / pool_timeout / connect_timeout : RDBMS pool & failover resilience
# - ssl / ssl_ca / tls / tls_ca_file : TLS/SSL options for RDBMS, MongoDB, or Redis
# - replica_set / read_preference : MongoDB Replica Set options
# - mode / sentinels / service_name : Redis mode ("standalone" | "sentinel" | "cluster")
# - connect_retries / connect_retry_delay / required : startup container-boot retry & optional non-fatal DB flag
DATABASES: dict = {
    # Example PostgreSQL storage:
     "storage": {
         "db_type": "postgresql",
         "host": os.getenv("DB_STORAGE_HOST"),
         "port": os.getenv("DB_STORAGE_PORT", ""),
         "username": os.getenv("DB_STORAGE_USERNAME", ""),
         "password": os.getenv("DB_STORAGE_PASSWORD", ""),
         "db_name": os.getenv("DB_STORAGE_DBNAME", ""),
         "pool_pre_ping": True,
         "pool_recycle": 1800,
         "connect_retries": 3,
         "connect_retry_delay": 1.5,
     },
    "cache": {
        "db_type": "redis",  # Required for AUTH tokens, sessions, and OTP/reset codes
        "host": os.getenv("DB_CACHE_HOST", ""),
        "port": os.getenv("DB_CACHE_PORT", ""),
        "username": os.getenv("DB_CACHE_USERNAME", ""),
        "password": os.getenv("DB_CACHE_PASSWORD", ""),
        "mode": "standalone",  # standalone | sentinel | cluster
        "retry_on_timeout": True,
        "connect_retries": 3,
        "connect_retry_delay": 1.5,
    },
     "audit": {
         "db_type": "mongodb",
         "host": os.getenv("DB_AUDIT_HOST", ""),
         "port": os.getenv("DB_AUDIT_PORT", ""),
         "username": os.getenv("DB_AUDIT_USERNAME", ""),
         "password": os.getenv("DB_AUDIT_PASSWORD", ""),
         "db_name": os.getenv("DB_STORAGE_DBNAME", ""),
         "auth_source": "admin",
         "connect_retries": 3,
         "connect_retry_delay": 1.5,
    },
}

# [ AUTH ]
# Settings for Strelka authentication, session cookie, and token/session providers
# - cache_alias: database alias in DATABASES used to store opaque tokens/sessions (default: "cache")
# - token_prefix / token_ttl: Redis key prefix and expiration (seconds) for API Bearer opaque tokens
# - session_prefix / session_ttl: Redis key prefix and expiration (seconds) for web/NiceGUI session IDs
# - session_id_key / session_cookie_name / session_cookie_max_age / session_cookie_same_site / session_cookie_https_only:
#   SessionMiddleware cookie settings (set session_cookie_https_only=True in production HTTPS)
# - ticket_prefix / ticket_ttl: short-lived single-use sign-in handoff ticket settings
# - require_email_verification: if True, newly signed-up accounts stay inactive until email code verified
#   (set False for username/password or email-less projects)
# - verification_prefix / verification_ttl / verification_code_length / verification_max_attempts / verification_resend_cooldown:
#   Redis OTP verification code settings stored in cache DB
# - password_reset_prefix / password_reset_ttl / password_reset_resend_cooldown:
#   Redis one-time password reset token settings
# - app_base_url / password_reset_path / password_reset_url:
#   Base URL and path for reset links in emails. Set APP_BASE_URL in production behind reverse proxies/Docker.
# - account_recovery_prefix / account_recovery_ttl / account_recovery_resend_cooldown / account_recovery_path / account_recovery_url / reveal_account_status_on_recovery:
#   Redis one-time self-service soft-delete recovery token and link settings.
APP_KEY: str = "kryptos"
AUTH: dict = {
    "require_email_verification": True,
    "session_cookie_https_only": False,
    "app_base_url": os.getenv("APP_BASE_URL") or None,
    "token_prefix": f"{APP_KEY}:auth:token:",
    "session_prefix": f"{APP_KEY}:auth:session:",
    "ticket_prefix": f"{APP_KEY}:auth:ticket:",
    "verification_prefix": f"{APP_KEY}:auth:verify:",
    "password_reset_prefix": f"{APP_KEY}:auth:reset:",
    "account_recovery_prefix": f"{APP_KEY}:auth:recover:",
    "two_factor_enabled": True,
    # "cache_alias": "cache",
    # "token_ttl": 3600,
    # "session_ttl": 86400,
    # "session_cookie_name": "strelka_session",
    # "session_cookie_same_site": "lax",
    # "reveal_account_status_on_recovery": True,
}
ACCESS_CONTROL: dict = {
    "key_prefix": f"{APP_KEY}:sec:",
}

# [ PASSWORD_POLICIES ]
# Configurable password complexity policy checked on signup, password change, and password reset.
# - password_minlength / password_lowercase / password_uppercase / password_digit / password_special
# PASSWORD_POLICIES: dict = {
#     "password_minlength": 8,
#     "password_lowercase": True,
#     "password_uppercase": True,
#     "password_digit": True,
#     "password_special": True,
# }

# [ MAIL ]
# Settings for Strelka asynchronous mail transport (`strelka.mails`)
# - backend: "console" (print/log emails locally without SMTP) or "smtp" (send via aiosmtplib)
# - host / port / username / password: SMTP server credentials (use .env in production)
# - use_tls: implicit TLS (usually port 465)
# - start_tls: STARTTLS upgrade (usually port 587)
# - from_email / from_name: default sender identity
# - timeout: SMTP operation timeout in seconds
MAIL: dict = {
    "backend": "console",  # switch to "smtp" in production
    "host": os.getenv("MAIL_HOST", "localhost"),
    "port": int(os.getenv("MAIL_PORT", "587")),
    "username": os.getenv("MAIL_USERNAME"),
    "password": os.getenv("MAIL_PASSWORD"),
    "from_email": os.getenv("MAIL_FROM_EMAIL", "noreply@strelka.local"),
    "from_name": os.getenv("MAIL_FROM_NAME", APP_NAME),
    # "use_tls": False,
    # "start_tls": True,
    # "timeout": 10,
}

# [ LOGGERS ]
# Available logger keys (unspecified keys inherit defaults from `strelka.conf.defaults.DEFAULT_LOGGERS`):
# - access     : access logs recorded by uvicorn
# - audit      : HTTP audit log
# - auth       : auth / security log
# - api        : API access log
# - business   : business logic log
# - db         : database log
# - middleware : middleware log
# - mail       : mail transport log
# - system     : system lifecycle log
# - task       : background & scheduled task log
#
# Per-logger options:
# - level  : minimum log level ("debug" | "info" | "warning" | "error" | "critical")
# - handler: list of outputs ("file" for ./strelka/logs/*.log, "stream" for terminal stdout)
#
# Usage in code:
#   from strelka.loggers import Logger
#   dblogger = Logger.loggers.get("db")
LOGGERS: dict = {
    "db": {"level": "info", "handler": ["stream"]},
    "system": {"level": "info", "handler": ["stream"]},
    "task": {"level": "info", "handler": ["stream"]},
    # "access": {"level": "info", "handler": []},
    # "audit": {"level": "info", "handler": []},
    # "auth": {"level": "info", "handler": []},
    # "api": {"level": "info", "handler": []},
    # "business": {"level": "info", "handler": []},
    # "middleware": {"level": "info", "handler": []},
    # "mail": {"level": "info", "handler": []},
}

# [ AUDIT_LOG ]
# Settings for StrelkaAuditLogMiddleware (records HTTP requests when DATABASES["audit"] is configured)
# - enabled: set False to skip request audit logging completely
# - max_payload_bytes: maximum request body size (in bytes) to parse and save (5 MB default; MongoDB BSON limit is 16 MB)
# - exclude_paths: URL path prefixes excluded from audit logging (e.g., NiceGUI internal traffic & OpenAPI docs)
# AUDIT_LOG: dict = {
#     "enabled": True,
#     "max_payload_bytes": 5 * 1024 * 1024,  # 5 MB
#     "exclude_paths": [
#         "/_nicegui",
#         "/_nicegui_ws",
#         "/_strelka",
#         "/favicon.ico",
#         "/docs",
#         "/redoc",
#         "/openapi.json",
#         "/api/v1/docs",
#         "/api/v1/redoc",
#         "/api/v1/openapi.json",
#         "/api/v1/admins/docs",
#         "/api/v1/admins/redoc",
#         "/api/v1/admins/openapi.json",
#     ],
# }

# [ CORS ]
# Settings for FastAPI CORSMiddleware
# - enabled: set True to enable Cross-Origin Resource Sharing for external web/mobile clients
# - allow_origins: list of allowed origin URLs (e.g., ["https://example.com"] or ["*"] for dev)
# - allow_credentials: allow cookies/Authorization headers across origins (cannot combine with allow_origins=["*"])
# - allow_methods / allow_headers: allowed HTTP methods and request headers
# CORS: dict = {
#     "enabled": False,
#     "allow_origins": [],
#     "allow_credentials": False,
#     "allow_methods": ["*"],
#     "allow_headers": ["*"],
# }

# [ DB_BACKUP ]
# Settings for automated DB backup, streaming AES-256-GCM encryption, and multi-destination storage
# - enabled: enable scheduled DB backup registration in TaskManager
# - targets: DB aliases in DATABASES to back up (default: ["storage", "audit"])
# - interval_seconds: scheduler interval in seconds (default: 86400 = 24 hours)
# - run_immediately: if True, run an initial backup shortly after server startup
# - strict_startup_check: if True, raise RuntimeError on startup when required DB CLI binaries or encryption key are missing
# - command_timeout_seconds: subprocess timeout per database dump command
# - compress: gzip-compress dump stream before AES-256-GCM encryption
# - destinations: list of storage targets ("local", "google_drive"). Falls back to local if fallback_to_local is True.
# - local: isolated local backup directory (outside /static) and retention rules
# - google_drive: Service Account JSON or OAuth2 Refresh Token credentials + target folder ID
# - encryption: streaming chunked AES-256-GCM settings (set BACKUP_ENCRYPTION_KEY in .env)
DB_BACKUP: dict = {
    "enabled": True,
    "targets": ["storage", "audit"],
    "interval_seconds": 86400,
    "run_immediately": False,
    "strict_startup_check": False,
    "command_timeout_seconds": 3600,
    "compress": True,
    "destinations": ["local"],
    "fallback_to_local": True,
    "local": {
        "directory": "./strelka/db_backups",
        "retention_days": 14,
        "max_files_per_alias": 30,
    },
    #"google_drive": {
    #    "auth_mode": "service_account",  # "service_account" | "oauth"
    #    "service_account_file": os.getenv("GDRIVE_SERVICE_ACCOUNT_FILE") or None,
    #    "service_account_json": os.getenv("GDRIVE_SERVICE_ACCOUNT_JSON") or None,
    #    "client_id": os.getenv("GDRIVE_CLIENT_ID") or None,
    #    "client_secret": os.getenv("GDRIVE_CLIENT_SECRET") or None,
    #    "refresh_token": os.getenv("GDRIVE_REFRESH_TOKEN") or None,
    #    "folder_id": os.getenv("GDRIVE_FOLDER_ID") or None,
    #    "retention_count": 30,
    #},
    "encryption": {
        "enabled": True,
        "algorithm": "AES-256-GCM",
        "key": os.getenv("BACKUP_ENCRYPTION_KEY") or None,
        "chunk_size": 1024 * 1024,
    },
}

# [ STATIC ]
# Settings for public static assets (logo, custom CSS/JS, favicon, fixed templates)
# - url_path: browser URL prefix mapped to the static folder (use static_url("...") in views)
# - directory: local directory path inside the project (mounted only when directory exists)
# STATIC: dict = {
#     "url_path": "/static",
#     "directory": "static",
# }

# [ UPLOAD ]
# Settings for runtime user file uploads and storage backends (`strelka.uploads`)
# - backend: "local" (./strelka/upload_files) or "s3" (S3-compatible object storage)
# - directory: root directory for local uploaded files (isolated from public static/ assets, non-executable)
# - subdirs: target subfolders organized by media/file category
# - date_partition: if True, store under YYYY/MM/ inside each category folder
# - chunk_size / max_file_size / category_max_sizes: streaming chunk size and per-category upload limits
# - allow_executables: if False (default), block executable/script files (.exe, .sh, .js, .html, .svg, etc.)
# - allowed_extensions / blocked_extensions / text_validation_extensions / text_validation_max_bytes
# - image_processing: optional Pillow resizing, EXIF stripping, and thumbnail generation settings
# - s3: S3-compatible bucket/credential/presigned URL settings when backend == "s3"
# UPLOAD: dict = {
#     "backend": "local",
#     "directory": "./strelka/upload_files",
#     "subdirs": {"image": "images", "video": "videos", "document": "documents", "other": "others"},
#     "date_partition": True,
#     "chunk_size": 1024 * 1024,
#     "max_file_size": 50 * 1024 * 1024,
#     "category_max_sizes": {
#         "image": 20 * 1024 * 1024,
#         "video": 2 * 1024 * 1024 * 1024,
#         "document": 50 * 1024 * 1024,
#     },
#     "allow_executables": False,
#     "text_validation_max_bytes": 10 * 1024 * 1024,
#     "image_processing": {
#         "enabled": True,
#         "create_thumbnail": True,
#         "thumbnail_max_size": [480, 480],
#         "max_width": None,
#         "max_height": None,
#         "strip_exif": True,
#         "auto_orient": True,
#     },
#     "s3": {
#         "bucket": os.getenv("S3_BUCKET", ""),
#         "region": os.getenv("S3_REGION", "ap-northeast-2"),
#         "endpoint_url": os.getenv("S3_ENDPOINT_URL") or None,
#         "access_key": os.getenv("S3_ACCESS_KEY") or None,
#         "secret_key": os.getenv("S3_SECRET_KEY") or None,
#         "prefix": os.getenv("S3_PREFIX", "uploads/"),
#         "presigned_ttl": 600,
#     },
# }

# [ I18N ]
# Settings for multi-language packs (core defaults merged with project locales/)
# - default_locale: fallback locale code (e.g., "ko", "en", "ja")
# - supported_locales: locales selectable in UI language switcher
# - locales_dir: project directory containing custom <locale>.json overrides
# - cookie_name: browser cookie storing selected language
# I18N: dict = {
#     "default_locale": "ko",
#     "supported_locales": ["ko", "en", "ja"],
#     "locales_dir": "locales",
#     "cookie_name": "strelka_lang",
#     "locale_labels": {"ko": "한국어", "en": "English", "ja": "日本語"},
# }

# [ TASKS ]
# Settings for background task queue and asynchronous periodic scheduler (`strelka.tasks`)
# - enabled: enable background workers and periodic scheduler during FastAPI lifespan
# - worker_concurrency: number of async background task worker coroutines
# - max_queue_size / max_history: pending queue limit and in-memory run history size
# - deleted_files_cleanup: scheduled purge for soft-deleted upload files (active when upload feature is used)
TASKS: dict = {
    "enabled": True,
    "worker_concurrency": 2,
    "max_queue_size": 100,
    "max_history": 100,
    "deleted_files_cleanup": {
        "enabled": True,
        "interval_seconds": 3600 * 12,
        "retention_seconds": 0,
        "batch_size": 100,
    },
}

# [ ACCESS_CONTROL ]
# Settings for StrelkaAccessControlMiddleware (Redis temporary IP block & repeated-error auto-blocker)
# - enabled: master switch for access control middleware (default: True)
# - auto_block_enabled / window_seconds / error_threshold / block_duration_seconds:
#   default auto-block policy (editable at runtime via Admin Console -> Security & Logs -> Access Control)
# - watch_status_codes: HTTP error codes counted toward auto-block (default: [401, 403, 404, 429])
# - anonymous_only: if True, only unauthenticated requests count toward error_threshold
# - trusted_proxies / allowlist_ips: CIDR/IP lists for reverse proxies (X-Forwarded-For) and never-block IPs
# - admin_allowed_ips: CIDR/IP allowlist for Admin UI/API (/admins*); empty list means unrestricted
# ACCESS_CONTROL: dict = {
#     "enabled": True,
#     "cache_alias": "cache",
#     "key_prefix": "strelka:sec:",
#     "auto_block_enabled": True,
#     "window_seconds": 60,
#     "error_threshold": 20,
#     "block_duration_seconds": 900,
#     "watch_status_codes": [401, 403, 404, 429],
#     "anonymous_only": True,
#     "trusted_proxies": [],
#     "allowlist_ips": [],
#     "admin_allowed_ips": [],
#     "exclude_paths": ["/_nicegui", "/_nicegui_ws", "/_strelka", "/static", "/favicon.ico"],
# }

# [ ADMIN_VIEWS / ADMIN_ROUTERS ]
# Selectively include or exclude built-in framework admin UI pages and admin API routers.
# Built-in Admin UI keys: "tasks_scheduler", "tasks_background", "system_logs", "access_control"
# Built-in Admin API keys: "tasks", "backups", "system_logs", "access_control", "maintenance"
# ADMIN_VIEWS: dict = {
#     "exclude": [],
# }
# ADMIN_ROUTERS: dict = {
#     "exclude": [],
# }

# [ NOTIFICATIONS ]
# Settings for Slack notifications and automatic ops/audit monitoring (`strelka.notifications`).
# - enabled: "auto" (active when any Slack webhook URL is configured), True (strict), or False (disabled)
# - environment: optional label (e.g., "prod", "staging") added alongside APP_NAME
# - slack.channels: named Slack channels mapped to Incoming Webhook URLs (also resolves SLACK_<CHANNEL>_WEBHOOK_URL)
# - monitoring.target_slack_channel: Slack channel receiving system/audit alerts (default: "srv_ops")
# - monitoring.log_channels: per-channel True/False toggle for SYSTEM_LOG_CHANNELS monitoring
# NOTIFICATIONS: dict = {
#     "enabled": "auto",
#     "environment": os.getenv("APP_ENV", ""),
#     "slack": {
#         "default_channel": "srv_ops",
#         "channels": {
#             "srv_ops": os.getenv("SLACK_SRV_OPS_WEBHOOK_URL") or os.getenv("SLACK_WEBHOOK_URL", ""),
#             "business": os.getenv("SLACK_BUSINESS_WEBHOOK_URL", ""),
#         },
#         "timeout_seconds": 5.0,
#     },
#     "monitoring": {
#         "enabled": True,
#         "target_slack_channel": "srv_ops",
#         "min_level": "ERROR",
#         "cooldown_seconds": 60,
#         "log_channels": {
#             "system": True,
#             "db": True,
#             "task": True,
#             "mail": True,
#             "middleware": True,
#             "auth": True,
#             "audit": True,
#             "api": True,
#             "business": True,
#         },
#         "audit": {
#             "enabled": True,
#             "watch_server_errors": True,
#             "watch_admin_forbidden": True,
#             "slow_request_ms": None,
#         },
#         "events": {
#             "unhandled_exception": True,
#             "auto_ip_block": True,
#             "backup_failure": True,
#         },
#         "db_health": {
#             "enabled": True,
#             "interval_seconds": 60,
#             "auto_reconnect": True,
#             "notify_recovery": True,
#             "exclude_aliases": [],
#         },
#     },
# }
