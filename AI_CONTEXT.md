Strelka Framework — AI Context Guide

    용도: 이 문서는 Strelka 프레임워크(pip install strelka) 기반으로 신규 웹 애플리케이션/API 서버를 설계·구현·유지보수할 때 AI 코딩 에이전트(IDE 어시스턴트 및 웹 채팅 AI)가 프로젝트 구조, 모듈 경로, CLI, 코딩 규약을 정확히 따르도록 제공하는 단일 컨텍스트 기준서입니다.
    참고: 내장 코어 Admin API 및 --with-auth/--with-files 스타터 API의 전체 엔드포인트·요청/응답 스키마는 함께 제공되는 **AI_API_CONTEXT.md**를 참조하세요 (strelka guide 명령으로 두 파일을 함께 복사 가능).

1. 프레임워크 한눈에 보기

    패키지명 / 요구 환경: strelka (Python >= 3.11)

    핵심 스택: FastAPI + NiceGUI + SQLAlchemy (Async) + Alembic (Forward-only) + Beanie/MongoDB + Redis + Pydantic v2 + Uvicorn

    아키텍처 원칙:

        프레임워크 코어는 strelka.* 패키지에 존재하며, 사용자 프로젝트는 컨벤션 기반 디렉터리에 도메인 코드(models, schemas, services, routers, views, tasks, locales)만 작성하면 main.py가 기동 시 자동 탐색(Auto-discovery)하여 연결합니다.

        하나의 FastAPI 앱(main:service_app)에 서비스 REST API(/api/v1/...), 관리자 REST API(/api/v1/admins/..., admin_app 서브마운트), 선택적 NiceGUI 웹 UI가 통합됩니다.

아키텍처 선택 및 프런트엔드 분리 가이드
서비스 유형 / 조건	권장 구성	핵심 이유 및 주의사항
사내 도구 · 백오피스 · B2B 대시보드 (동시 UI 세션 수십~수백)	기본 풀스택 (FastAPI + NiceGUI)	단일 Python 코드베이스로 UI/API/어드민을 가장 빠르게 구축. --workers N 또는 멀티 인스턴스 시 NiceGUI WebSocket 상태가 프로세스 메모리에 있으므로 리버스 프록시 Sticky Session 설정 필수
중소규모 공개 영업 웹앱 (SEO 랜딩 + 인증 후 업무 UI)	정적 HTML 랜딩 + NiceGUI 하이브리드	비로그인 방문자용 홍보·가격 페이지(/, /pricing 등)만 일반 FastAPI HTMLResponse/Jinja2로 서빙(WebSocket 미연결·SEO 대응)하고, 로그인 후 대시보드·어드민만 NiceGUI 사용
대규모 공개 B2C · 고도화 커스텀 UI · 수천+ 동시 접속	--api-only 백엔드 + 별도 프런트엔드 분리	strelka project --api-only --with-auth + CORS.enabled = True로 API/Auth/RBAC/배치/백업 백엔드만 제공하고 앞단은 Next.js/React/Vue로 분리. (사내 관리자 /admins만 NiceGUI로 두고 admin_allowed_ips로 접근 제한하는 병행 구성도 가능)
2. 표준 프로젝트 구조 및 자동 탐색 규칙

strelka project <name> 으로 생성되는 프로젝트 구조:
Text

<project_root>/
├── .env / .env.example        # SECRET_KEY, MAIL_*, BACKUP_ENCRYPTION_KEY 등 비밀값
├── main.py                    # ASGI 엔트리포인트 (service_app, admin_app, 자동 등록)
├── settings.py                # 프로젝트 설정 (strelka.conf.defaults 와 자동 deep-merge)
├── models/                    # SQLAlchemyBase / MongoBase 모델 (*.py)
├── schemas/                   # Pydantic v2 요청/응답 스키마 (*.py)
├── services/                  # 비즈니스 로직 (트랜잭션, ServiceError 발생)
├── routers/
│   ├── services/<name>.py     # /api/v1/<name> 자동 마운트 (router 객체 필수)
│   └── admins/<name>.py       # /api/v1/admins/<name> 자동 마운트 (require_admin 자동 적용)
├── views/                     # NiceGUI 페이지 (NICEGUI["enabled"] = True 일 때)
│   ├── index.py               # 루트 페이지 (@service_page("/"))
│   ├── services/              # 서비스 페이지 & menus.py (SERVICE_MENU_ITEMS)
│   └── admins/                # 관리자 페이지 & menus.py (ADMIN_MENU_ITEMS)
├── tasks/                     # @background_task / @scheduled_task (*.py 자동 임포트)
├── locales/                   # ko.json, en.json, ja.json (코어 다국어 팩과 deep-merge)
├── migrations/                # Alembic 마이그레이션 (strelka db makemigrations 시 자동 생성)
├── static/                    # 공개 정적 파일 (/static 마운트, 폴더 존재 시 활성화)
└── strelka/                   # 런타임 산출물 (PID, 로그, 업로드 파일, 로컬 백업) -> Git 제외

자동 등록(Auto-Discovery) 규칙

    RDBMS / MongoDB 모델 (models/*.py):

        서버 기동(또는 마이그레이션) 시 models 패키지를 재귀 스캔하여 SQLAlchemyBase / MongoBase 서브클래스를 자동 수집합니다.

        __db_alias__ (예: ["storage"])가 settings.DATABASES의 별칭과 일치하는 DB에만 테이블/컬렉션이 바인딩됩니다.

    REST API 라우터 (routers/):

        routers/services/<name>.py의 router: APIRouter -> service_app에 {API_PREFIX}/<name> (기본 /api/v1/<name>)로 마운트됩니다.

        routers/admins/<name>.py의 router: APIRouter -> admin_app에 /<name> (전체 경로 /api/v1/admins/<name>)로 마운트되며, admin_app 전역의 Depends(require_admin) 가드가 자동 적용됩니다.

        파일명이 프레임워크 내장 관리자 라우터 키(tasks, backups, system_logs, access_control, maintenance)와 같으면 사용자 라우터가 내장 라우터를 우선 오버라이드합니다.

    NiceGUI 뷰 (views/):

        NICEGUI["enabled"]가 True이면 views/ 하위를 알파벳 순으로 자동 임포트합니다.

        views/admins/가 존재하면 내장 관리자 페이지(tasks_scheduler /admins/tasks/scheduler, tasks_background /admins/tasks/background, system_logs /admins/system-logs, access_control /admins/access-control)가 자동 등록됩니다(동일 경로를 사용자 뷰로 선언하면 오버라이드, 또는 ADMIN_VIEWS["exclude"]로 비활성화).

        SERVICE_MENU_ITEMS / ADMIN_MENU_ITEMS에 등록된 내부 경로는 기동 시 validate_menus()가 검증합니다.

    백그라운드·스케줄 태스크 (tasks/*.py):

        기동 시 tasks/ 하위 .py 파일을 자동 임포트하여 @background_task, @scheduled_task를 TaskManager에 등록합니다.

    인증/RBAC 시드 (services/rbac.py):

        Auth 스타터가 설치된 경우 기동 시 sync_rbac_defaults_and_permissions()가 실행되어 코드에 선언된 require_permission(...) / 메뉴 권한을 DB와 자동 동기화합니다.

3. CLI 명령어 레퍼런스
Bash

# 1) 프로젝트 및 도메인 스캐폴딩
strelka project <name|.> [--target-dir DIR] [--with-auth] [--with-files] [--api-only]
strelka init_auth [--project-dir DIR] [--with-files] [--force]
strelka service_app <name> [--project-dir DIR] [--api-only] [--no-model] [--force]
strelka admin_app <name> [--project-dir DIR] [--api-only] [--no-model] [--force]

# 2) DB 스키마 마이그레이션 (RDBMS 전용: postgresql, mysql, sqlite / Forward-only)
strelka db makemigrations [-m "message"] [--alias storage] [--empty]
strelka db status [--alias storage] [--no-diff]

# 3) 서버 실행 및 프로세스 제어
strelka run [--host 127.0.0.1] [--port 8000] [--reload] [--workers N] [-d|--daemon] [--app main:service_app]
strelka stop [--timeout 10] [--force]
strelka status

# 4) 설정/상태 점검, 관리자 계정, AI 컨텍스트 내보내기
strelka config list [key] [--depth N] [--no-defaults]
strelka config get [key] [--no-defaults] [--show-secrets]
strelka check [--skip-db] [--detail]
strelka create_admin [--email EMAIL] [--password PW] [--nickname NAME]  # Users 모델 필수 컬럼(BirthDateMixin 등 추가 시 포함) 동적 탐지
strelka guide [--output-dir DIR] [--only {all,context,api}] [--force]
strelka version

# 5) 암호화 DB 백업 (AES-256-GCM) & Slack 알림 테스트
strelka backup {check,keygen,backup,list,verify,decrypt,restore} [options]
strelka notify {status,test,send} [options]

    마이그레이션 주의: strelka db는 makemigrations와 status만 제공합니다(init 및 downgrade/롤백 미지원). 첫 makemigrations 시 migrations/ 초기화 및 기존 create_all() DB의 0001_initial_baseline 스냅샷을 자동 생성하며, 서버 기동 시 auto_migrate=True(기본값)로 최신 리비전까지 자동 업그레이드됩니다. 단일 서버 --workers N 환경은 strelka/db_migration_<alias>.lock 파일 락으로 보호되며, 다중 컨테이너/서버 분산 환경에서는 auto_migrate: False로 끄고 배포 파이프라인에서 별도 실행하세요.

        PostgreSQL 타입 변경 & 기존 DB 주의: VARCHAR -> INTEGER 같은 비호환 타입 변경 리비전에는 생성된 .py 파일에 postgresql_using="..."을 수동 추가한 뒤 alembic -c migrations/alembic.ini upgrade head로 적용하세요(생성된 alembic.ini에 [loggers] 섹션이 없어 Alembic CLI는 오류 외 출력을 표시하지 않음). 또한 타 프로젝트에서 쓰던 외부 DB에 alembic_version 테이블이 남아 있으면 Can't locate revision identified by '0001' 오류가 발생하므로 새 DB/스키마를 쓰거나 alembic_version을 정리하세요.
        관리자 계정 및 인증 안내: 일반 회원가입(/signup)은 항상 user 역할로만 생성됩니다. 최초 관리자 계정은 반드시 strelka create_admin으로 생성하세요(실행 시 대상 Target storage DB를 먼저 출력). require_email_verification=True 환경에서 미인증 계정이 /signin 로그인 시 ACCOUNT_INACTIVE 오류 아래 "이메일 인증하러 가기 →" 버튼이 노출되어 /signup?mode=verify&email=...로 바로 이동할 수 있습니다.

4. 정확한 strelka.* Import 맵

AI는 아래 실제 패키지 경로만 사용해야 합니다. (구버전/내부 경로인 backends.*, examples.* 사용 금지)
영역	정확한 Import 경로	주요 심볼
설정/API	strelka	settings, ImproperlyConfigured, get_api_base_prefix, get_api_docs_urls
DB 커넥터	strelka.databases	DBConnectionManager, get_db_conn, check_db_health, reconnect_db_conn
RDBMS 모델	strelka.databases.models.rdbms	SQLAlchemyBase, Mapped, mapped_column, String, Integer, Boolean, DateTime, Text, datetime
RDBMS 믹스인	strelka.databases.models.rdbms.commons / .users	IdxULIDMixin, IdxIntegerMixin, IdxUUIDMixin, CreatedAtMixin, UpdatedAtMixin, IsActiveMixin, IsDeletedMixin, IsPublicMixin, TwoFactorMixin (선택 믹스인: FirstNameMixin, LastNameMixin, BirthDateMixin)
MongoDB 모델	strelka.databases.models.mongo / .users	MongoBase, Document, Indexed, Field, Annotated, PydanticObjectId, TwoFactorMixin (선택: FirstNameMixin, LastNameMixin, BirthDateMixin)
인증/RBAC/2FA	strelka.authentications	get_current_user, require_authenticated, require_role, require_admin, require_permission, register_permission, is_email_verification_required, is_two_factor_enabled, should_require_two_factor, TwoFactorChallengeService, TwoFactorSetupService, TwoFactorResetService, hash_password, verify_password, validate_password_policy
도메인 예외	strelka.exceptions	ServiceError, BadRequestError, UnauthorizedError, ForbiddenError, NotFoundError, ConflictError, TooManyRequestsError, ServiceUnavailableError
NiceGUI 코어	strelka.views	strelka_page, service_layout, admin_layout, sidebar_layout, render_kpi_cards, KpiCardItem, render_kpi_skeleton, render_card_skeleton, render_table_skeleton, render_loading_spinner, loading_scope, set_loading, build_table_columns, confirm_dialog, extract_error_message, notify_success, notify_error, notify_warning, notify_info, get_request_user, user_has_role, user_has_permission, static_url
태스크	strelka.tasks	background_task, scheduled_task, enqueue_task, register_interval_task, get_task_manager
다국어	strelka.i18n	t, get_current_locale, get_supported_locales, reload_translations
메일	strelka.mails	send_mail, MailAttachment, InlineImage
파일 스토리지	strelka.storages	get_storage_backend, get_upload_settings, plan_upload_policy, inspect_magic_bytes, validate_structured_text, process_image_bytes, parse_http_range, sanitize_filename
로거	strelka.loggers	Logger (Logger.loggers.get("business" | "db" | "auth" | "api" | "mail" | "task" | ...))
알림(Slack)	strelka.notifications	send_notification, emit_monitoring_alert, get_notifications_status, validate_notifications_config
5. 도메인별 최소 표준 구현 패턴
5.1 모델 (models/orders.py)
Python

# import modules
from strelka.databases.models.rdbms.commons import (
    CreatedAtMixin,
    IdxULIDMixin,
    IsDeletedMixin,
    UpdatedAtMixin,
)
from . import Mapped, SQLAlchemyBase, String, mapped_column


class Orders(IdxULIDMixin, CreatedAtMixin, UpdatedAtMixin, IsDeletedMixin, SQLAlchemyBase):
    __tablename__ = "orders"
    __db_alias__ = ["storage"]
    __init_rows__ = []

    title: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)

    참고: 스캐폴딩된 models/__init__.py가 SQLAlchemyBase, Mapped, mapped_column, MongoBase 등을 재노출하므로 from . import ...와 from strelka.databases.models.rdbms import ... 모두 동일하게 동작합니다. IdxULIDMixin은 id: str(26) PK를 제공합니다.

MongoDB(Beanie) 모델 예시 (DATABASES에 "storage" 또는 별도 alias의 db_type="mongodb" 설정 시):
Python

# import modules
from datetime import datetime
from . import Field, Indexed, MongoBase


class EventLogs(MongoBase):
    __db_alias__ = ["audit"]

    event_type: Indexed(str)
    created_at: datetime = Field(default_factory=datetime.now)

    class Settings:
        name = "event_logs"

5.2 스키마 (schemas/orders.py)
Python

# import modules
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class OrderCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    status: str
    created_at: datetime | None = None

5.3 서비스 (services/orders.py)

DB 세션은 반드시 get_db_conn(alias=...)로 획득하고 async with storage_db.transaction(): 내에서 처리합니다. 비즈니스 오류는 HTTPException 대신 ServiceError 하위 클래스를 발생시킵니다.
Python

# import modules
from sqlalchemy import select
from strelka.databases import get_db_conn
from strelka.exceptions import NotFoundError, ServiceUnavailableError
from models.orders import Orders


def _get_storage():
    conn = get_db_conn("storage")
    if conn is None:
        raise ServiceUnavailableError("Database 'storage' is unavailable.", code="DATABASE_UNAVAILABLE")
    return conn


async def list_orders() -> list[Orders]:
    db = _get_storage()
    stmt = select(Orders).where(Orders.is_deleted.is_(False)).order_by(Orders.created_at.desc())
    return list(await db.select(stmt))


async def create_order(title: str) -> Orders:
    db = _get_storage()
    async with db.transaction():
        row = Orders(title=title.strip())
        await db.insert(row)
        return row


async def get_order_or_404(order_id: str) -> Orders:
    db = _get_storage()
    rows = await db.select(select(Orders).where(Orders.id == order_id, Orders.is_deleted.is_(False)))
    if not rows:
        raise NotFoundError("Order not found.", code="ORDER_NOT_FOUND")
    return rows[0]

    고급 SQLAlchemy 탈출구 (AsyncSession 직접 제어): async with db.transaction() as session:을 사용하면 **표준 SQLAlchemy AsyncSession**을 그대로 받아 selectinload, 복잡한 JOIN, text() 쿼리 등을 제한 없이 실행할 수 있습니다. (필요 시 db.session_maker, db.conn(AsyncEngine) 직접 접근도 가능)
    Python

    async with db.transaction() as session:
        res = await session.execute(select(Orders).options(selectinload(Orders.items)))
        orders = res.scalars().all()

    커넥터 기본 메서드:

        SQLAlchemyConnector: db.select(stmt), db.insert(instance), db.insert_many(instances), db.update(stmt), db.delete(stmt), async with db.transaction() as session:

        RedisConnector: await cache.select(key), await cache.insert(key, val, ex=ttl), await cache.update(key, val, ex=ttl), await cache.delete(key), await cache.delete_pattern(pattern)

        API 에러 응답 규약: ServiceError(message, code="...") 발생 시 FastAPI 핸들러가 {"detail": message, "code": code} JSON으로 자동 변환합니다.

5.4 REST API 라우터 (routers/services/orders.py, routers/admins/orders.py)
Python

# routers/services/orders.py
# import modules
from fastapi import Depends
from strelka.authentications import require_authenticated
from schemas.orders import OrderCreateRequest, OrderResponse
from services.orders import create_order, list_orders
from . import APIRouter

router = APIRouter(tags=["orders"])


@router.get("", response_model=list[OrderResponse], dependencies=[Depends(require_authenticated)])
async def api_list_orders():
    return await list_orders()


@router.post("", response_model=OrderResponse, status_code=201, dependencies=[Depends(require_authenticated)])
async def api_create_order(payload: OrderCreateRequest):
    return await create_order(payload.title)

Python

# routers/admins/orders.py (admin_app이 자동으로 require_admin 적용)
# import modules
from fastapi import Depends
from strelka.authentications import require_permission
from schemas.orders import OrderResponse
from services.orders import list_orders
from . import APIRouter

router = APIRouter(tags=["admin-orders"])


@router.get(
    "",
    response_model=list[OrderResponse],
    dependencies=[Depends(require_permission("admin.orders.view"))],
)
async def api_admin_list_orders():
    return await list_orders()

기본 제공 및 스타터 API 요약 (상세 스펙: AI_API_CONTEXT.md)
구분	Prefix (기본 /api/v1)	제공 범위	비고
코어 Admin	/admins/tasks	작업 큐·스케줄러 상태/실행/토글/주기	strelka.routers.admins 내장 (ADMIN_ROUTERS 제외/오버라이드 가능)
코어 Admin	/admins/backups	암호화 백업 상태/사전점검/수동 실행	admin.backups.manage 권한
코어 Admin	/admins/system_logs	인메모리 시스템 로그 조회/초기화	admin.system_logs.{view,manage}
코어 Admin	/admins/access_control	IP/CIDR 차단 목록·수동 차단·자동 차단 정책	admin.access_control.{view,manage}
코어 Admin	/admins/maintenance	시스템 CPU/메모리 및 DB 헬스체크(/healthcheck)	require_admin 보호
Auth 스타터	/auth, /users	로그인(Bearer/세션 + 선택적 TOTP 2FA)·가입(email/password/nickname)·이메일인증·2FA 설정/이메일 해제·비번초기화·탈퇴복구	--with-auth / init_auth 설치 시 (기본 Users는 email, password, nickname + TwoFactorMixin 구성)
Admin 스타터	/admins/users, /admins/roles, /admins/permissions	회원 관리·2FA 강제 해제·일괄작업·역할·권한 동기화	--with-auth / init_auth 설치 시
Files 스타터	/files	업로드·다운로드·Range 스트리밍·썸네일·접근요청	--with-files 설치 시
문서 / 내부	/docs, /admins/docs, /_strelka/*	Service/Admin Swagger & OpenAPI JSON, 세션/언어 브리지	AI_API_CONTEXT.md 참고
5.5 NiceGUI 뷰 및 메뉴 (views/services/, views/admins/)

    스캐폴딩된 views/services/__init__.py가 service_page, service_layout, service_dashboard_layout, ui, t, notify_success, notify_warning, notify_error, extract_error_message 및 로딩/스켈레톤 헬퍼(render_kpi_skeleton, render_card_skeleton, render_table_skeleton, render_loading_spinner, loading_scope, set_loading)를 재노출합니다(service_dashboard_layout은 SERVICE_MENU_ITEMS가 연결된 sidebar_layout 래퍼).

    스캐폴딩된 views/admins/__init__.py가 admin_page, 프로젝트 로컬 admin_layout(ADMIN_MENU_ITEMS 자동 주입), KpiCardItem, render_kpi_cards, render_kpi_skeleton, render_card_skeleton, render_table_skeleton, render_loading_spinner, loading_scope, set_loading, ui, t 등을 재노출합니다(@admin_page("/orders", ...) -> 실제 URL /admins/orders, 기본 roles=("admin",)).

    비동기 로딩 UX (Skeleton & Spinner): 대시보드·차트·KPI·목록 페이지 작성 시 레이아웃 진입 전 await로 화면을 블로킹하지 말고, 먼저 render_kpi_skeleton() / render_card_skeleton(height_class="h-64") 등으로 플레이스홀더를 그린 뒤 ui.timer(0.01, load_fn, once=True)로 비동기 조회하세요. 조회/저장/새로고침 시에는 with loading_scope(refresh_btn, table):로 버튼·테이블·셀렉트에 Quasar 로딩 스피너를 표시할 수 있습니다.

    --with-files는 백엔드/API(models/files.py, schemas/files.py, services/files.py, routers/services/files.py)만 생성하므로, 파일 업로드 웹 UI 작성 시 ui.upload에 on_rejected 콜백과 except ServiceError(FILE_TOO_LARGE 등 -> notify_warning) 처리를 함께 연결해 브라우저 차단/용량 초과를 사용자에게 안내하세요.

Python

# views/services/orders.py
# import modules
from fastapi import Request
from strelka.exceptions import ServiceError
from strelka.views import extract_error_message, notify_error, notify_success
from services.orders import create_order, list_orders
from . import service_dashboard_layout, service_page, ui


@service_page("/orders", auth_required=True)
async def orders_page(request: Request):
    with service_dashboard_layout(title="Orders", request=request):
        title_input = ui.input("Title").classes("w-72")
        rows_container = ui.column().classes("w-full gap-2")

        async def _refresh():
            rows_container.clear()
            items = await list_orders()
            with rows_container:
                for item in items:
                    ui.label(f"{item.title} ({item.status})")

        async def _submit():
            try:
                await create_order(title_input.value or "")
                title_input.value = ""
                notify_success("Created")
                await _refresh()
            except ServiceError as exc:
                notify_error(extract_error_message(exc, request=request))

        ui.button("Create", on_click=_submit).props("color=primary no-caps")
        await _refresh()

사이드바 메뉴 등록:

    계층형 순서 및 다국어를 제어하려면 views/services/menus.py (SERVICE_MENU_ITEMS) 또는 views/admins/menus.py (ADMIN_MENU_ITEMS)에 추가합니다.

    children: [...]으로 2-Depth 이상 접이식(collapsible) 서브메뉴를 구성할 수 있으며(현재 경로가 속한 브랜치는 초기 렌더링 시 자동 펼침, 상위 그룹 클릭 시 토글·경로 지정 시 이동), roles / permissions로 사용자별 노출을 자동 필터링합니다.

5.6 백그라운드 및 스케줄 태스크 (tasks/orders.py)
Python

# import modules
from strelka.tasks import background_task, enqueue_task, scheduled_task


@background_task("orders.notify", description="Send order notification")
async def notify_order_task(order_id: str) -> dict[str, str]:
    return {"order_id": order_id, "sent": "ok"}


@scheduled_task("orders.daily_summary", interval_seconds=3600, run_immediately=False)
async def hourly_order_summary() -> str:
    return "completed"

# 서비스/라우터에서 호출: enqueue_task()는 **동기 함수**이므로 await 하지 않음 (즉시 TaskRunRecord 반환)
# record = enqueue_task("orders.notify", order_id="...")  # 또는 enqueue_task(notify_order_task, order_id="...")
# 완료 대기가 필요하면: done = await get_task_manager().wait_for_record(record.id, timeout=5.0)
# @scheduled_task 즉시 실행: await get_task_manager().trigger_job_now("orders.daily_summary")

5.7 다국어 (locales/ko.json, locales/en.json, locales/ja.json)

    프로젝트 locales/{ko,en,ja}.json은 strelka.i18n.defaults 위에 deep-merge 됩니다.

    UI/메시지에서 t("orders.title", request=request, default="Orders") 형태로 호출합니다.

    규칙: ko.json에 키를 추가·변경할 때 en.json과 ja.json에도 반드시 동일한 키 구조를 유지합니다.

5.8 Slack 비즈니스 알림 (strelka.notifications)
Python

# import modules
from strelka.notifications import send_notification

# DB 트랜잭션 커밋 완료 후 호출 (`channel`은 settings.NOTIFICATIONS["slack"]["channels"] 키)
await send_notification(
    f"신규 수주 #{order.id}가 등록되었습니다.",
    channel="business",
    title="New Order",
    fields={"Customer": customer_name, "Amount": f"{amount:,} KRW"},
    link=f"https://example.com/admins/orders/{order.id}",
)

    참고: channel이 settings.NOTIFICATIONS["slack"]["channels"]에 없으면 NotFoundError, 활성 상태에서 URL이 비어 있으면 ServiceUnavailableError가 발생합니다. (Slack 장애로 업무 트랜잭션을 실패시키지 않으려면 raise_on_error=False 사용)

6. settings.py 및 핵심 인프라 설정

settings.py에 명시한 키만 strelka.conf.defaults.FRAMEWORK_DEFAULTS와 deep-merge 되므로 필요한 설정만 선언하면 됩니다.

    SECRET_KEY (필수): .env에서 os.getenv("SECRET_KEY", "")로 로드.

    DATABASES (필요한 별칭만 구성; DB-less 앱은 {} 가능):

        "storage": 주 저장소 (db_type: "sqlite" | "postgresql" | "mysql" | "mongodb")

        "cache": Redis (--with-auth 사용 시 필수, 미사용 프로젝트에서는 생략 가능. mode: "standalone" | "sentinel" | "cluster")

        "audit": MongoDB (선택 사항 — StrelkaAuditLogMiddleware HTTP 감사 로그 저장용. 미설정 시 감사 로그 DB 저장만 스킵되고 정상 기동)

        HA/장애대응 옵션: hosts, url/uri, pool_pre_ping, pool_recycle, ssl, tls, connect_retries, connect_retry_delay, required (False면 기동 시 비치명적)

        마이그레이션 옵션: RDBMS 커넥터의 auto_migrate (기본 True, 다중 서버 분산 배포 시 False 설정 가능)

    AUTH: require_email_verification, two_factor_enabled (bool, 기본 False — True일 때만 사용자별 TOTP 2FA 설정/로그인 챌린지/메일 해제 /disable-2fa 활성화), two_factor_issuer, session_cookie_https_only, app_base_url, token_ttl, session_ttl 등 (관리자 계정은 strelka create_admin으로만 생성)

    ACCESS_CONTROL: Redis 기반 IP/CIDR 차단, trusted_proxies, allowlist_ips, admin_allowed_ips (/admins* 허용 IP, Admin Console에서 런타임 수정 가능), auto_block_enabled / error_threshold / block_duration_seconds

    NOTIFICATIONS: enabled ("auto" | True | False), environment, slack.channels (srv_ops, business 등 자유 추가, .env SLACK_<CHANNEL>_WEBHOOK_URL 폴백), monitoring (target_slack_channel, min_level, cooldown_seconds, log_channels True/False 맵, audit, events, db_health — 전체 DB 단일 주기적 헬스체크 databases.check_health)

    NICEGUI: {"enabled": True | False, "title": ...}

    ADMIN_VIEWS / ADMIN_ROUTERS: {"include": [...], "exclude": [...]}로 내장 관리자 기능 선택 비활성화

    TASKS / DB_BACKUP / MAIL / UPLOAD / CORS / I18N / LOGGERS: 모두 기본값 내장 (strelka config list / strelka config get으로 키·병합 결과 확인)

        MAIL["backend"] = "console"(기본값)일 때 인증 코드 등 발송 내역은 터미널 stdout과 MAIL_LOGGER(/admins/system-logs mail 채널) 양쪽에 기록됩니다.

        UPLOAD의 allowed_extensions(내부 카테고리 리스트)나 blocked_extensions는 리스트 교체 방식으로 병합되므로 기본 목록을 유지하며 확장하려면 DEFAULT_ALLOWED_EXTENSIONS / DEFAULT_BLOCKED_EXTENSIONS를 펼쳐서([*DEFAULT_..., ...]) 지정하세요.

7. AI 코딩 시 필수 준수 규칙 (Guardrails)
DO (반드시 수행)

    Python Import 순서 준수: 파일 최상단(from __future__ 제외)에 # import modules 주석을 두고, import ... (알파벳 순) -> 한 줄 띄우고 표준/서드파티 from ... import ... (알파벳 순) -> 프로젝트 내부/상대 from ... import ... (알파벳 순)으로 작성합니다.

    예외 일관성: services/ 계층에서는 ServiceError 하위 예외(BadRequestError, NotFoundError, ConflictError, ForbiddenError, UnauthorizedError, ServiceUnavailableError)를 발생시킵니다. FastAPI 라우터는 전역 핸들러가 JSON 응답으로 자동 변환하며, NiceGUI 뷰에서는 except ServiceError as exc: + extract_error_message(exc, request=request)로 처리합니다.

    DB 변경 워크플로우: SQLAlchemy 모델을 추가·수정한 뒤에는 strelka db makemigrations -m "..."를 실행하고, strelka db status로 차이를 확인합니다.

    인증/권한 연동: 관리자 API에는 Depends(require_permission("...")) (참고: require_permission(*permissions: str)는 description 인자를 받지 않으며, 권한 설명은 DB /admins/permissions에서 관리), 관리자 UI에는 @admin_page(..., permissions=(...,))를 부여해 RBAC 자동 동기화 대상에 포함시킵니다(라우터/뷰 밖에서 코드만 선언할 때는 register_permission("...") 사용).

    보안 수칙: SECRET_KEY, DB 비밀번호, 백업 암호화 키, SMTP/S3 자격증명은 절대 코드에 하드코딩하지 않고 .env와 os.getenv(...)를 사용합니다.

    테스트 작성: 신규 도메인은 pytest (asyncio_mode = "auto") + httpx/TestClient 또는 서비스 단위 테스트로 검증합니다.

DON'T (절대 금지)

    strelka.* 외 과거 경로 사용 금지: from backends... 또는 examples/... 경로를 참조하지 않습니다.

    임의 DB 엔진/클라이언트 생성 금지: 핸들러나 서비스 내부에서 create_async_engine(...)이나 redis.asyncio.from_url(...)을 직접 생성하지 않고 반드시 get_db_conn(alias)를 사용합니다.

    웹 요청 루프 블로킹 금지: async 라우터/뷰 핸들러 내에서 time.sleep, 동기 requests, 블로킹 subprocess.run을 직접 호출하지 않습니다(asyncio.to_thread 또는 @background_task 사용).

    메뉴-라우트 불일치 방치 금지: ADMIN_MENU_ITEMS / SERVICE_MENU_ITEMS에 등록한 경로는 반드시 대응하는 @admin_page / @service_page가 존재해야 하며, 내장 페이지를 ADMIN_VIEWS["exclude"]로 뺐다면 메뉴에서도 함께 제거합니다.

    Admin IP 잠금 실수 방지: ACCESS_CONTROL.admin_allowed_ips를 비어 있지 않은 목록으로 설정할 때는 현재 관리자 접속 IP(self_ip)가 포함되어야 접근 차단을 피할 수 있습니다.