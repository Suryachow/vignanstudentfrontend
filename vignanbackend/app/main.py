"""
Vignan Admissions Backend – FastAPI + PostgreSQL.
Production-ready for AWS EC2: connection pooling, structured logging,
lifespan management, PayU gateway, Email/SMS OTP, S3 document storage.
"""
import hashlib
import io
import json
import logging
import logging.config
from contextlib import asynccontextmanager
import random
import smtplib
import string
import uuid
from datetime import datetime, date, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional
from urllib.parse import quote

import pandas as pd
from fastapi import FastAPI, UploadFile, File, HTTPException, Depends, Query, Request, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, JSONResponse, Response
from fastapi.exceptions import RequestValidationError
from sqlalchemy import select, or_, text
from sqlalchemy.ext.asyncio import AsyncSession

from config import (
    CORS_ORIGINS,
    CORS_PERMISSIVE,
    API_BASE_URL,
    STUDENT_APP_URL,
    FRONTEND_PAYMENT_RETURN_URL,
    PAYU_MERCHANT_KEY,
    PAYU_MERCHANT_SALT,
    PAYU_PAYMENT_URL,
    SMTP_HOST,
    SMTP_PORT,
    SMTP_USER,
    SMTP_PASSWORD,
    SMTP_FROM,
    SMTP_USE_TLS,
    OTP_EXPIRY_MINUTES,
    OWNER_DATABASE_URL,
    OWNER_VALIDATION_API_URL,
    DEFAULT_ORGANIZATION_ID,
    AWS_ACCESS_KEY_ID,
    AWS_SECRET_ACCESS_KEY,
    AWS_S3_BUCKET_NAME,
    AWS_REGION,
    USE_S3,
)
import boto3
from botocore.exceptions import ClientError
from database import get_db, AsyncSessionLocal, engine, Base
from owner_database import _init_owner_db, get_owner_db, owner_engine, OwnerSessionLocal
from owner_models import OwnerMasterUser, AccessToken as AccessTokenModel
from db_init import ensure_database_exists, ensure_owner_database_exists
from models import (
    Lead as LeadModel,
    Payment as PaymentModel,
    PaymentApplication,
    PersonalInfo as PersonalInfoModel,
    PermanentAddress as PermanentAddressModel,
    SecEducation as SecEducationModel,
    InterDiploma as InterDiplomaModel,
    UgEducation as UgEducationModel,
    PgEducation as PgEducationModel,
    ExamSchedule as ExamScheduleModel,
    StepCache as StepCacheModel,
    Coupon as CouponModel,
    DocumentUpload as DocumentUploadModel,
    OtpStore as OtpStoreModel,
    MasterUser as MasterUserModel,
    Organization as OrganizationModel,
    AdminRequest as AdminRequestModel,
    AdminUser as AdminUserModel,
    UsageLog as UsageLogModel,
    FollowUp as FollowUpModel,
)
from auth import hash_password, verify_password, create_access_token, decode_token
from payment_qa import (
    log_callback_hash_fail,
    log_callback_missing_txnid,
    log_callback_response_capture,
    log_callback_success,
    log_init_fail,
    log_init_success,
)
from sms_otp import send_sms_otp
from schemas import (
    Lead,
    Payment,
    CouponCreate,
    CouponValidateRequest,
    PersonalInfo,
    SecEducation,
    InterDiploma,
    ExamSchedule,
    PermanentAddress,
    PaymentApplicationCreate,
    StepCachePayload,
    OtpSendRequest,
    OtpVerifyRequest,
    StudentPhasePayload,
    PayUInitRequest,
    ApplicationSubmitPayload,
    MasterLoginRequest,
    AdminLoginRequest,
    RequestAccessPayload,
    AdminUserCreate,
    AdminUserUpdate,
    CounsellorCreate,
    AdminRequestReview,
    AccessKeyLoginRequest,
    AccessTokenCreate,
    AdminLoginBody,
    SendTokenEmailBody,
    StudentRegisterPayload,
    StudentLoginPasswordPayload,
    LeadContactChannelPayload,
    ForgotPasswordRequest,
    ForgotPasswordReset,
    OrganizationCreate,
    OrganizationUpdate,
)

# ── Production Logging ────────────────────────────────────────────────────
from config import DEBUG as _DEBUG

logging.basicConfig(
    level=logging.DEBUG if _DEBUG else logging.WARNING,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("vignan")


# ── Lifespan (startup / shutdown) ─────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Warm the DB connection pool on startup; release cleanly on shutdown."""
    logger.warning("[startup] Vignan backend starting…")
    # Warm pool – runs a lightweight SELECT 1 so the first real request isn't slow
    try:
        async with AsyncSessionLocal() as _s:
            await _s.execute(text("SELECT 1"))
        logger.warning("[startup] DB pool warmed successfully.")
    except Exception as e:
        logger.error("[startup] DB warm-up failed: %s", e)
    yield
    # Graceful shutdown – dispose all pooled connections
    await engine.dispose()
    logger.warning("[shutdown] DB engine disposed. Goodbye.")


async def _auto_assign_lead(db: AsyncSession, lead_or_app):
    """Auto-assigns a lead or application to an available admin (round-robin)."""
    result = await db.execute(select(AdminUserModel).where(AdminUserModel.is_active == True))
    admins = result.scalars().all()
    if not admins:
        return
    chosen = random.choice(admins)
    lead_or_app.assigned_to = chosen.id


app = FastAPI(
    title="Vignan Admissions API",
    description="Production backend for Vignan University student admissions portal.",
    version="2.0.0",
    lifespan=lifespan,
    # Disable interactive API docs in production (DEBUG=false)
    docs_url="/docs" if _DEBUG else None,
    redoc_url="/redoc" if _DEBUG else None,
    openapi_url="/openapi.json" if _DEBUG else None,
)

# Until payment module is complete: permissive CORS so student app / PayU flows work. Then set CORS_PERMISSIVE=false.
_origins_for_cors = (
    list(CORS_ORIGINS)
    if (CORS_ORIGINS and not CORS_PERMISSIVE)
    else (list(CORS_ORIGINS) if CORS_ORIGINS else ["http://localhost:5175", "http://127.0.0.1:5175", "http://localhost:5174", "http://localhost:5176", "http://localhost:5178"])
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins_for_cors,
    allow_origin_regex=r"^https?://.*" if CORS_PERMISSIVE else r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)


def _add_cors_to_response(response: JSONResponse, request: Request) -> JSONResponse:
    """Add CORS headers so browser allows cross-origin requests (e.g. student app on 5175 -> API on 8000)."""
    origin = request.headers.get("origin") or ""
    if origin and (CORS_PERMISSIVE or "localhost" in origin or "127.0.0.1" in origin):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "*"
    return response


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    response = JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    return _add_cors_to_response(response, request)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    response = JSONResponse(status_code=422, content={"detail": exc.errors()})
    return _add_cors_to_response(response, request)


@app.exception_handler(Exception)
async def catch_all_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Ensure 500 and any uncaught error responses get CORS headers (else browser reports CORS error)."""
    import logging
    logging.getLogger("uvicorn.error").exception("Unhandled exception: %s", exc)
    response = JSONResponse(status_code=500, content={"detail": "Internal server error"})
    return _add_cors_to_response(response, request)


def _cors_headers_for_origin(origin: str) -> dict:
    """Return CORS headers to allow the given origin (for OPTIONS or any response)."""
    return {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Credentials": "true",
        "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
        "Access-Control-Allow-Headers": "*",
    }


def _resolve_cors_origin(request: Request) -> Optional[str]:
    """Get origin from Origin header, or derive from Referer for same-host (dev)."""
    origin = (request.headers.get("origin") or "").strip()
    if origin and (CORS_PERMISSIVE or "localhost" in origin or "127.0.0.1" in origin):
        return origin
    # Fallback: some browsers/setups omit Origin; use Referer for /api/ from known dev hosts
    referer = (request.headers.get("referer") or request.headers.get("referrer") or "").strip()
    if referer and ("localhost" in referer or "127.0.0.1" in referer):
        # Use scheme + host + port from Referer as origin (no path)
        from urllib.parse import urlparse
        try:
            p = urlparse(referer)
            port = f":{p.port}" if p.port and p.port not in (80, 443) else ""
            return f"{p.scheme}://{p.hostname or p.netloc}{port}" or None
        except Exception:
            pass
    # Last resort for /api/: allow student app origin so payment and payu/init work
    if CORS_PERMISSIVE and request.url.path.startswith("/api/"):
        return "http://localhost:5175"
    return None


@app.middleware("http")
async def add_cors_headers_for_localhost(request: Request, call_next):
    """Ensure CORS headers on every response so student app (5175) can call /api/payment/* and /api/payu/*."""
    origin = _resolve_cors_origin(request)
    # Explicit OPTIONS (preflight) so browser always gets CORS
    if request.method == "OPTIONS" and origin:
        return Response(status_code=200, headers=_cors_headers_for_origin(origin))
    try:
        response = await call_next(request)
    except Exception:
        response = JSONResponse(status_code=500, content={"detail": "Internal server error"})
        if origin:
            for k, v in _cors_headers_for_origin(origin).items():
                response.headers[k] = v
        return response
    # Always set CORS when we have an origin
    if origin:
        for k, v in _cors_headers_for_origin(origin).items():
            response.headers[k] = v
    return response


# ── Health / liveness endpoints (AWS ALB target group health checks) ───────
@app.get("/health", tags=["Health"], summary="Deep health check – DB connectivity")
async def health_check(db: AsyncSession = Depends(get_db)):
    """Returns 200 OK with DB status. Used by AWS ALB/Route53 health checks."""
    try:
        await db.execute(text("SELECT 1"))
        db_ok = True
    except Exception as e:
        logger.error("Health check DB error: %s", e)
        db_ok = False
    if not db_ok:
        raise HTTPException(status_code=503, detail="Database unavailable")
    return {
        "status": "ok",
        "db": "connected",
        "version": "2.0.0",
        "service": "vignan-admissions-backend",
    }


@app.get("/ping", tags=["Health"], summary="Lightweight ping – no DB")
async def ping():
    """Instant liveness check. No DB query – use for high-frequency LB probes."""
    return {"pong": True}


# --- Helpers ---


def _safe_int(v, default=0):
    try:
        return int(v)
    except (ValueError, TypeError):
        return default


async def _log_usage(
    db: AsyncSession,
    user_type: str,
    user_id: int,
    feature: str,
    action: Optional[str] = None,
    organization_id: Optional[int] = None,
    metadata_json: Optional[str] = None,
):
    """Record usage for master panel monitoring."""
    try:
        log = UsageLogModel(
            user_type=user_type,
            user_id=user_id,
            organization_id=organization_id,
            feature=feature,
            action=action,
            metadata_json=metadata_json,
        )
        db.add(log)
        await db.flush()
    except Exception:
        pass


def _bearer_token(authorization: Optional[str] = Header(None)) -> Optional[str]:
    if not authorization or not authorization.startswith("Bearer "):
        return None
    return authorization[7:].strip()


async def get_master_db():
    """Yield DB session for master panel: owner DB if OWNER_DATABASE_URL set, else org DB."""
    if owner_engine and OwnerSessionLocal:
        async with OwnerSessionLocal() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise
    else:
        async with AsyncSessionLocal() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise


async def get_current_master(
    request: Request,
    authorization: Optional[str] = Header(None),
    db: AsyncSession = Depends(get_master_db),
):
    token = _bearer_token(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="Missing or invalid authorization")
    payload = decode_token(token)
    if not payload or payload.get("role") != "master":
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    MasterUserCls = getattr(request.app.state, "master_user_model", MasterUserModel)
    result = await db.execute(select(MasterUserCls).where(MasterUserCls.id == payload.get("user_id")))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return {"id": user.id, "email": user.email, "name": user.name}


async def get_current_admin(
    authorization: Optional[str] = Header(None),
    db: AsyncSession = Depends(get_db),
):
    token = _bearer_token(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="Missing or invalid authorization")
    payload = decode_token(token)
    if not payload or payload.get("role") != "admin":
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    try:
        user_id = int(payload.get("user_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    result = await db.execute(select(AdminUserModel).where(AdminUserModel.id == user_id))
    user = result.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Session expired or inactive. Please log in again.")
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "organization_id": user.organization_id,
    }


async def get_current_admin_optional(
    authorization: Optional[str] = Header(None),
    db: AsyncSession = Depends(get_db),
):
    """Same as get_current_admin but returns None instead of 401 when no/invalid token. Allows admin panel to work with or without real login."""
    token = _bearer_token(authorization)
    if not token:
        return None
    payload = decode_token(token)
    if not payload or payload.get("role") != "admin":
        return None
    try:
        user_id = int(payload.get("user_id"))
    except (TypeError, ValueError):
        return None
    result = await db.execute(select(AdminUserModel).where(AdminUserModel.id == user_id))
    user = result.scalar_one_or_none()
    if not user or not user.is_active:
        return None
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "organization_id": user.organization_id,
    }


def lead_to_dict(row) -> dict:
    d = {
        "_id": str(row.id),
        "id": row.id,
        "studentName": row.student_name,
        "pNumber": row.p_number,
        "email": row.email or "",
        "program": row.program,
        "specialization": row.specialization,
        "campus": row.campus,
        "applicationStatus": row.application_status,
        "callStatus": row.call_status,
        "leadType": row.lead_type,
        "created_date": row.created_at.isoformat() if row.created_at else None,
        "createdAt": row.created_at.isoformat() if row.created_at else None,
    }
    for attr in ("telecall_at", "whatsapp_at", "sms_at", "email_at", "assigned_at", "assignment_type"):
        if hasattr(row, attr):
            val = getattr(row, attr, None)
            if hasattr(val, "isoformat"):
                d[attr] = val.isoformat()
            else:
                d[attr] = val
    return d


def payment_to_dict(row) -> dict:
    return {
        "_id": str(row.id),
        "id": row.id,
        "txid": row.txid,
        "amount": row.amount,
        "key": row.key,
        "productInfo": row.product_info,
        "firstName": row.first_name,
        "email": row.email,
        "phone": row.phone,
        "lastName": row.last_name,
        "surl": row.surl,
        "furl": row.furl,
        "hashed": row.hashed,
        "addr1": row.addr1,
        "city": row.city,
        "state": row.state,
        "country": row.country,
        "customNote": row.custom_note,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


# --- Predefined access tokens (seeded into owner DB for instant admin login) ---

PREDEFINED_ACCESS_TOKENS = [
    {"token_key": "NITIN-CRM-DEMO-001", "organization_name": "Demo College", "official_email": "admin@democollege.local"},
    {"token_key": "NITIN-CRM-DEMO-002", "organization_name": "Test Institute", "official_email": "admin@testinstitute.local"},
    {"token_key": "NITIN-CRM-DEMO-003", "organization_name": "Sample Organization", "official_email": "admin@sampleorg.local"},
]


async def seed_predefined_tokens():
    """Insert predefined token keys into owner DB if they do not exist. Idempotent."""
    if not OwnerSessionLocal:
        return
    async with OwnerSessionLocal() as session:
        try:
            for item in PREDEFINED_ACCESS_TOKENS:
                result = await session.execute(
                    select(AccessTokenModel).where(AccessTokenModel.token_key == item["token_key"])
                )
                if result.scalar_one_or_none() is not None:
                    continue
                token = AccessTokenModel(
                    token_key=item["token_key"],
                    organization_name=item["organization_name"],
                    official_email=item["official_email"],
                    notes="Predefined seed key for instant admin login",
                    is_used=False,
                )
                session.add(token)
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# --- Startup: ensure database exists, then create all tables ---

@app.on_event("startup")
async def startup():
    from config import DATABASE_URL
    _init_owner_db()
    ensure_database_exists(DATABASE_URL)
    if OWNER_DATABASE_URL:
        ensure_owner_database_exists(OWNER_DATABASE_URL)
        from owner_database import owner_engine as oe
        from owner_models import OwnerBase
        if oe is not None:
            async with oe.begin() as conn:
                await conn.run_sync(OwnerBase.metadata.create_all)
        await seed_predefined_tokens()
        app.state.master_user_model = OwnerMasterUser
        app.state.use_owner_db = True
    else:
        app.state.master_user_model = MasterUserModel
        app.state.use_owner_db = False
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    # Migrate phone columns from INTEGER to BIGINT (10-digit numbers can exceed int32)
    for stmt in [
        "ALTER TABLE leads ALTER COLUMN p_number TYPE BIGINT",
        "ALTER TABLE payments_all ALTER COLUMN phone TYPE BIGINT",
        "ALTER TABLE personal_info ALTER COLUMN student_ph TYPE BIGINT",
        "ALTER TABLE personal_info ALTER COLUMN parent_ph TYPE BIGINT",
    ]:
        try:
            async with engine.begin() as c:
                await c.execute(text(stmt))
        except Exception:
            pass
    # Add student password and contact-tracking columns if missing
    for stmt in [
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255)",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS telecall_at TIMESTAMP",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS whatsapp_at TIMESTAMP",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS sms_at TIMESTAMP",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS email_at TIMESTAMP",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS assigned_at TIMESTAMP",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS assignment_type VARCHAR(50)",
        "ALTER TABLE payment_applications ADD COLUMN IF NOT EXISTS telecall_at TIMESTAMP",
        "ALTER TABLE payment_applications ADD COLUMN IF NOT EXISTS whatsapp_at TIMESTAMP",
        "ALTER TABLE payment_applications ADD COLUMN IF NOT EXISTS sms_at TIMESTAMP",
        "ALTER TABLE payment_applications ADD COLUMN IF NOT EXISTS email_at TIMESTAMP",
        "ALTER TABLE personal_info ADD COLUMN IF NOT EXISTS telecall_at TIMESTAMP",
        "ALTER TABLE personal_info ADD COLUMN IF NOT EXISTS whatsapp_at TIMESTAMP",
        "ALTER TABLE personal_info ADD COLUMN IF NOT EXISTS sms_at TIMESTAMP",
        "ALTER TABLE personal_info ADD COLUMN IF NOT EXISTS email_at TIMESTAMP",
    ]:
        try:
            async with engine.begin() as c:
                await c.execute(text(stmt))
        except Exception:
            pass
    # Coupons: organization_id and expires_at
    for stmt in [
        "ALTER TABLE coupons ADD COLUMN IF NOT EXISTS organization_id INTEGER REFERENCES organizations(id)",
        "ALTER TABLE coupons ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP",
    ]:
        try:
            async with engine.begin() as c:
                await c.execute(text(stmt))
        except Exception:
            pass
    try:
        async with engine.begin() as c:
            await c.execute(text("ALTER TABLE coupons DROP CONSTRAINT IF EXISTS coupons_code_key"))
    except Exception:
        pass
    try:
        async with engine.begin() as c:
            await c.execute(text("ALTER TABLE coupons ADD CONSTRAINT uq_coupons_org_code UNIQUE (organization_id, code)"))
    except Exception:
        pass
    # Multi-tenant: organization_id on leads and payment_applications; subscription on organizations
    for stmt in [
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS organization_id INTEGER REFERENCES organizations(id)",
        "ALTER TABLE payment_applications ADD COLUMN IF NOT EXISTS organization_id INTEGER REFERENCES organizations(id)",
        "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS subscription_status VARCHAR(50) DEFAULT 'active'",
        "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS subscription_plan VARCHAR(100)",
        "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS subscription_expires_at TIMESTAMP",
    ]:
        try:
            async with engine.begin() as c:
                await c.execute(text(stmt))
        except Exception:
            pass
    # Backfill organization_id for existing rows (use first org)
    try:
        async with AsyncSessionLocal() as session:
            first_org = (await session.execute(select(OrganizationModel).order_by(OrganizationModel.id).limit(1))).scalars().first()
            if first_org:
                await session.execute(text("UPDATE leads SET organization_id = :oid WHERE organization_id IS NULL"), {"oid": first_org.id})
                await session.execute(text("UPDATE payment_applications SET organization_id = :oid WHERE organization_id IS NULL"), {"oid": first_org.id})
                await session.commit()
    except Exception:
        pass
    # Migrate detail tables: add lead_id if missing
    for table_name in ["personal_info", "personal_address", "secondary_education", "inter_diploma"]:
        try:
            async with engine.begin() as c:
                await c.execute(text(f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS lead_id INTEGER"))
                await c.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table_name}_lead_id ON {table_name} (lead_id)"))
        except Exception:
            pass
    # Log Jio SMS status for OTP (mobile)
    try:
        from app.config import JIO_SMS_USERNAME, JIO_SMS_PASSWORD
        if JIO_SMS_USERNAME and JIO_SMS_PASSWORD:
            print("Jio SMS: configured (OTP will be sent to mobile via Jio).")
        else:
            print("Jio SMS: NOT configured. Set JIO_SMS_USERNAME and JIO_SMS_PASSWORD in .env to send OTP to mobile.")
    except Exception:
        pass
    # PayU QA monitoring: ensure payment_qa logs are visible (PAYU_QA <json> lines)
    import logging
    _qa_log = logging.getLogger("payment_qa")
    _qa_log.setLevel(logging.INFO)
    if not _qa_log.handlers:
        _h = logging.StreamHandler()
        _h.setFormatter(logging.Formatter("%(message)s"))
        _qa_log.addHandler(_h)
    _qa_log.propagate = False  # we handle it here so PAYU_QA appears in console


# --- Master panel: setup (first master only), login, and protected routes ---

@app.post("/api/master/setup", summary="Create first master user (only when no master exists)")
async def api_master_setup(
    request: Request,
    body: MasterLoginRequest,
    db: AsyncSession = Depends(get_master_db),
):
    """Call once to create your master account. Fails if any master user already exists. Uses owner DB when OWNER_DATABASE_URL is set."""
    from sqlalchemy import func
    MasterUserCls = getattr(request.app.state, "master_user_model", MasterUserModel)
    result = await db.execute(select(func.count(MasterUserCls.id)))
    n = result.scalar() or 0
    if n > 0:
        raise HTTPException(status_code=400, detail="Master user already exists")
    master = MasterUserCls(
        email=body.email.strip().lower(),
        password_hash=hash_password(body.password),
        name="Master",
    )
    db.add(master)
    await db.flush()
    token = create_access_token(master.email, master.id, "master")
    return {"access_token": token, "token_type": "bearer", "user": {"id": master.id, "email": master.email, "name": master.name}}


@app.post("/api/master/login", summary="Master panel login")
async def api_master_login(
    request: Request,
    body: MasterLoginRequest,
    db: AsyncSession = Depends(get_master_db),
):
    """Uses owner DB when OWNER_DATABASE_URL is set, else org DB."""
    MasterUserCls = getattr(request.app.state, "master_user_model", MasterUserModel)
    result = await db.execute(select(MasterUserCls).where(MasterUserCls.email == body.email.strip().lower()))
    user = result.scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = create_access_token(user.email, user.id, "master")
    return {"access_token": token, "token_type": "bearer", "user": {"id": user.id, "email": user.email, "name": user.name}}


@app.get("/api/master/requests", summary="List admin access requests (master only)")
async def api_master_list_requests(
    db: AsyncSession = Depends(get_db),
    master: dict = Depends(get_current_master),
):
    await _log_usage(db, "master", master["id"], "requests", "list")
    result = await db.execute(select(AdminRequestModel).order_by(AdminRequestModel.requested_at.desc()))
    rows = result.scalars().all()
    return [
        {
            "id": r.id,
            "organization_name": r.organization_name,
            "official_email": r.official_email,
            "status": r.status,
            "requested_at": r.requested_at.isoformat() if r.requested_at else None,
            "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
            "notes": r.notes,
        }
        for r in rows
    ]


@app.post("/api/master/requests/{request_id:int}/review", summary="Approve or reject a request (master only)")
async def api_master_review_request(
    request_id: int,
    body: AdminRequestReview,
    db: AsyncSession = Depends(get_db),
    master: dict = Depends(get_current_master),
):
    result = await db.execute(select(AdminRequestModel).where(AdminRequestModel.id == request_id))
    req = result.scalar_one_or_none()
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail="Request already reviewed")
    req.status = body.status
    req.reviewed_by_master_id = master["id"]
    req.reviewed_at = datetime.utcnow()
    req.notes = body.notes
    await db.flush()
    if body.status == "approved":
        org = OrganizationModel(name=req.organization_name, official_email=req.official_email, status="active")
        db.add(org)
        await db.flush()
        # Optionally create first admin user with temp password; master can set proper one in Manage Admins
        default_password = "ChangeMe123"
        admin_user = AdminUserModel(
            organization_id=org.id,
            email=req.official_email,
            password_hash=hash_password(default_password),
            name=req.organization_name,
            role="SUPER_ADMIN",
            is_active=True,
        )
        db.add(admin_user)
        await db.flush()
    await _log_usage(db, "master", master["id"], "requests", "review", metadata_json=json.dumps({"request_id": request_id, "status": body.status}))
    return {"ok": True, "status": body.status}


@app.get("/api/master/organizations", summary="List organizations (master only)")
async def api_master_list_organizations(
    db: AsyncSession = Depends(get_db),
    master: dict = Depends(get_current_master),
):
    await _log_usage(db, "master", master["id"], "organizations", "list")
    result = await db.execute(select(OrganizationModel).order_by(OrganizationModel.id.desc()))
    rows = result.scalars().all()
    return [
        {
            "id": o.id,
            "name": o.name,
            "official_email": o.official_email,
            "domain": o.domain,
            "status": o.status,
            "subscription_status": getattr(o, "subscription_status", None) or "active",
            "subscription_plan": getattr(o, "subscription_plan", None),
            "subscription_expires_at": o.subscription_expires_at.isoformat() if getattr(o, "subscription_expires_at", None) else None,
            "created_at": o.created_at.isoformat() if o.created_at else None,
        }
        for o in rows
    ]


@app.post("/api/master/organizations", summary="Create organization (master only)")
async def api_master_create_organization(
    body: OrganizationCreate,
    db: AsyncSession = Depends(get_db),
    master: dict = Depends(get_current_master),
):
    existing = (await db.execute(select(OrganizationModel).where(OrganizationModel.official_email == body.official_email))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail="Organization with this official email already exists")
    
    org = OrganizationModel(
        name=body.name,
        official_email=body.official_email,
        domain=body.domain,
        status=body.status
    )
    db.add(org)
    await db.flush()
    await _log_usage(db, "master", master["id"], "organizations", "create", organization_id=org.id, metadata_json=json.dumps({"name": org.name}))
    return {"id": org.id, "name": org.name, "official_email": org.official_email}


@app.patch("/api/master/organizations/{org_id:int}", summary="Update organization (master only)")
async def api_master_update_organization(
    org_id: int,
    body: OrganizationUpdate,
    db: AsyncSession = Depends(get_db),
    master: dict = Depends(get_current_master),
):
    result = await db.execute(select(OrganizationModel).where(OrganizationModel.id == org_id))
    org = result.scalar_one_or_none()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    
    if body.name is not None:
        org.name = body.name
    if body.official_email is not None:
        org.official_email = body.official_email
    if body.domain is not None:
        org.domain = body.domain
    if body.status is not None:
        org.status = body.status
        
    await db.flush()
    await _log_usage(db, "master", master["id"], "organizations", "update", organization_id=org.id)
    return {"ok": True}


@app.delete("/api/master/organizations/{org_id:int}", summary="Delete organization and its admins (master only)")
async def api_master_delete_organization(
    org_id: int,
    db: AsyncSession = Depends(get_db),
    master: dict = Depends(get_current_master),
):
    result = await db.execute(select(OrganizationModel).where(OrganizationModel.id == org_id))
    org = result.scalar_one_or_none()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    
    # Delete admins first manually to verify logic, though cascade might handle it
    # Ideally use ORM cascade, but explicit delete is safer here
    await db.execute(text("DELETE FROM admin_users WHERE organization_id = :oid"), {"oid": org_id})
    await db.execute(text("DELETE FROM organizations WHERE id = :oid"), {"oid": org_id}) # Direct delete to ensure commit
    # OR
    # await db.delete(org) 
    # But reloading org might be needed if I already fetched it?
    # db.delete(org) is fine since I fetched it in current session.
    # Reverting to db.delete(org) but since I ran raw SQL for admins, I should be careful.
    # Actually, if I run raw SQL, the session object 'org' might be stale but delete should work on commit.
    
    # Let's stick to ORM for org delete
    # db.delete(org) -> wait, if I deleted admins via SQL, ORM might not know relations are gone?
    # Simple approach:
    # db.delete(org) -> if cascade is not set in DB, this fails.
    # So I will do:
    # 1. Delete associated usage logs? (Maybe keep them for history or set null?)
    # 2. Delete admins (AdminUserModel)
    # 3. Delete org
    
    # Check if delete admins required
    admins_res = await db.execute(select(AdminUserModel).where(AdminUserModel.organization_id == org_id))
    for admin in admins_res.scalars().all():
        await db.delete(admin)
        
    await db.delete(org)
    await db.flush()
    
    await _log_usage(db, "master", master["id"], "organizations", "delete", organization_id=org_id)
    return {"ok": True}



@app.get("/api/master/admins", summary="List admin users (master only)")
async def api_master_list_admins(
    organization_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    master: dict = Depends(get_current_master),
):
    await _log_usage(db, "master", master["id"], "admins", "list")
    q = select(AdminUserModel).join(OrganizationModel, AdminUserModel.organization_id == OrganizationModel.id)
    if organization_id is not None:
        q = q.where(AdminUserModel.organization_id == organization_id)
    q = q.order_by(AdminUserModel.id.desc())
    result = await db.execute(q)
    rows = result.scalars().all()
    return [
        {
            "id": a.id,
            "organization_id": a.organization_id,
            "email": a.email,
            "name": a.name,
            "role": a.role,
            "is_active": a.is_active,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in rows
    ]


@app.post("/api/master/admins", summary="Create admin user (master only). Only Super Admins; counsellors are created by Super Admin in the admin panel.")
async def api_master_create_admin(
    body: AdminUserCreate,
    db: AsyncSession = Depends(get_db),
    master: dict = Depends(get_current_master),
):
    if (body.role or "").strip().upper() == "COUNSELLOR":
        raise HTTPException(
            status_code=400,
            detail="Counsellors cannot be created from the Master Panel. Create them as Super Admin in the admin panel, under Counsellor Accounts.",
        )
    org = (await db.execute(select(OrganizationModel).where(OrganizationModel.id == body.organization_id))).scalar_one_or_none()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    existing = (await db.execute(select(AdminUserModel).where(AdminUserModel.email == body.email.strip().lower()))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered as admin")
    admin = AdminUserModel(
        organization_id=body.organization_id,
        email=body.email.strip().lower(),
        password_hash=hash_password(body.password),
        name=body.name or body.email,
        role=body.role,
        is_active=True,
    )
    db.add(admin)
    await db.flush()
    await _log_usage(db, "master", master["id"], "admins", "create", organization_id=body.organization_id, metadata_json=json.dumps({"email": admin.email}))
    return {"id": admin.id, "email": admin.email, "organization_id": admin.organization_id}


@app.patch("/api/master/admins/{admin_id:int}", summary="Update admin user (master only)")
async def api_master_update_admin(
    admin_id: int,
    body: AdminUserUpdate,
    db: AsyncSession = Depends(get_db),
    master: dict = Depends(get_current_master),
):
    result = await db.execute(select(AdminUserModel).where(AdminUserModel.id == admin_id))
    admin_row = result.scalar_one_or_none()
    if not admin_row:
        raise HTTPException(status_code=404, detail="Admin not found")
    if body.role is not None and (body.role or "").strip().upper() == "COUNSELLOR":
        raise HTTPException(
            status_code=400,
            detail="Counsellors cannot be created or set from the Master Panel. Use the admin panel (Counsellor Accounts) as Super Admin.",
        )
    if body.password is not None:
        admin_row.password_hash = hash_password(body.password)
    if body.name is not None:
        admin_row.name = body.name
    if body.role is not None:
        admin_row.role = body.role
    if body.is_active is not None:
        admin_row.is_active = body.is_active
    await db.flush()
    await _log_usage(db, "master", master["id"], "admins", "update", organization_id=admin_row.organization_id, metadata_json=json.dumps({"admin_id": admin_id}))
    return {"ok": True}


@app.delete("/api/master/admins/{admin_id:int}", summary="Delete admin user (master only)")
async def api_master_delete_admin(
    admin_id: int,
    db: AsyncSession = Depends(get_db),
    master: dict = Depends(get_current_master),
):
    result = await db.execute(select(AdminUserModel).where(AdminUserModel.id == admin_id))
    admin = result.scalar_one_or_none()
    if not admin:
        raise HTTPException(status_code=404, detail="Admin not found")
        
    await db.delete(admin)
    await db.flush()
    await _log_usage(db, "master", master["id"], "admins", "delete", organization_id=admin.organization_id, metadata_json=json.dumps({"admin_id": admin_id}))
    return {"ok": True}



@app.get("/api/master/usage", summary="Usage logs (master only)")
async def api_master_usage(
    user_type: Optional[str] = Query(None),
    organization_id: Optional[int] = Query(None),
    limit: int = Query(100, le=500),
    db: AsyncSession = Depends(get_db),
    master: dict = Depends(get_current_master),
):
    await _log_usage(db, "master", master["id"], "usage", "view")
    q = select(UsageLogModel).order_by(UsageLogModel.created_at.desc()).limit(limit)
    if user_type:
        q = q.where(UsageLogModel.user_type == user_type)
    if organization_id is not None:
        q = q.where(UsageLogModel.organization_id == organization_id)
    result = await db.execute(q)
    rows = result.scalars().all()
    return [
        {
            "id": r.id,
            "user_type": r.user_type,
            "user_id": r.user_id,
            "organization_id": r.organization_id,
            "feature": r.feature,
            "action": r.action,
            "metadata_json": r.metadata_json,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


# --- Owner-only: access tokens (when OWNER_DATABASE_URL set); validate endpoint for org backends ---

async def get_owner_db_safe():
    """Yield owner DB session; raise 503 if owner DB not configured."""
    if not owner_engine or not OwnerSessionLocal:
        raise HTTPException(status_code=503, detail="Owner database not configured")
    async with OwnerSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


@app.post("/api/validate-access-key", summary="Validate access key (called by org backend or used by admin login)")
async def api_validate_access_key(body: AccessKeyLoginRequest, db_owner: AsyncSession = Depends(get_owner_db_safe)):
    """
    When owner DB is configured: validate the access key and return org details.
    Org backend calls this (or uses OWNER_VALIDATION_API_URL) when admin logs in with access_key.
    """
    key = (body.access_key or "").strip()
    if not key:
        return {"valid": False, "organization_name": None, "official_email": None}
    result = await db_owner.execute(
        select(AccessTokenModel).where(AccessTokenModel.token_key == key)
    )
    row = result.scalar_one_or_none()
    if not row:
        return {"valid": False, "organization_name": None, "official_email": None}
    return {
        "valid": True,
        "organization_name": row.organization_name,
        "official_email": row.official_email,
    }


@app.get("/api/master/tokens", summary="List access tokens (master only, owner DB)")
async def api_master_list_tokens(
    db_owner: AsyncSession = Depends(get_owner_db_safe),
    master: dict = Depends(get_current_master),
):
    result = await db_owner.execute(select(AccessTokenModel).order_by(AccessTokenModel.created_at.desc()))
    rows = result.scalars().all()
    return [
        {
            "id": r.id,
            "token_key": r.token_key,
            "organization_name": r.organization_name,
            "official_email": r.official_email,
            "notes": r.notes,
            "is_used": r.is_used,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "used_at": r.used_at.isoformat() if r.used_at else None,
        }
        for r in rows
    ]


@app.post("/api/master/tokens", summary="Create access token (master only, owner DB)")
async def api_master_create_token(
    body: AccessTokenCreate,
    db_owner: AsyncSession = Depends(get_owner_db_safe),
    master: dict = Depends(get_current_master),
):
    import secrets
    token_key = secrets.token_urlsafe(32)
    obj = AccessTokenModel(
        token_key=token_key,
        organization_name=(body.organization_name or "").strip() or "Organization",
        official_email=(body.official_email or "").strip().lower(),
        notes=body.notes,
        is_used=False,
    )
    db_owner.add(obj)
    await db_owner.flush()
    return {
        "id": obj.id,
        "token_key": token_key,
        "organization_name": obj.organization_name,
        "official_email": obj.official_email,
        "message": "Share this token key with the organization. They enter it on the admin login page to get access.",
    }


def _send_access_key_email(to_email: str, organization_name: str, token_key: str) -> bool:
    """Send access key to the given email via SMTP. Returns True if sent."""
    if not SMTP_HOST or not SMTP_USER or not SMTP_PASSWORD:
        return False
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = "Your CRM Admin Access Key"
        msg["From"] = SMTP_FROM or SMTP_USER
        msg["To"] = to_email
        body = (
            f"Hello,\n\n"
            f"Your access key for {organization_name} is:\n\n"
            f"  {token_key}\n\n"
            f"Use this key on the admin login page: enter it in the 'Access key (from CRM provider)' field. "
            f"You will get instant access; change your password after first login if prompted.\n\n"
            f"Do not share this key with anyone else.\n"
        )
        msg.attach(MIMEText(body, "plain"))
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            if SMTP_USE_TLS:
                server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(msg["From"], to_email, msg.as_string())
        return True
    except Exception:
        return False


def _send_counsellor_welcome_email(to_email: str, name: str, password: str) -> bool:
    """Send login details to a new counsellor. Returns True if sent."""
    if not SMTP_HOST or not SMTP_USER or not SMTP_PASSWORD:
        return False
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = "Welcome to the CRM Team - Your Account Details"
        msg["From"] = SMTP_FROM or SMTP_USER
        msg["To"] = to_email
        body = (
            f"Hello {name},\n\n"
            f"An account has been created for you as a Counsellor in the CRM.\n\n"
            f"Login Details:\n"
            f"  Email: {to_email}\n"
            f"  Password: {password}\n\n"
            f"Please log in and change your password for security.\n"
        )
        msg.attach(MIMEText(body, "plain"))
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            if SMTP_USE_TLS:
                server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(msg["From"], to_email, msg.as_string())
        return True
    except Exception:
        return False


@app.post("/api/master/tokens/{token_id:int}/send-email", summary="Send access key by email (master only)")
async def api_master_send_token_email(
    token_id: int,
    body: Optional[SendTokenEmailBody] = None,
    db_owner: AsyncSession = Depends(get_owner_db_safe),
    master: dict = Depends(get_current_master),
):
    """Email the token key. Uses body.to_email if provided and valid, else the token's official_email. Requires SMTP_* env vars."""
    result = await db_owner.execute(select(AccessTokenModel).where(AccessTokenModel.id == token_id))
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Token not found")
    to_email = (body and body.to_email and body.to_email.strip()) or (row.official_email or "").strip()
    to_email = to_email.lower()
    if not to_email or "@" not in to_email:
        raise HTTPException(status_code=400, detail="Provide a valid email (Send to) or ensure the token has a valid official email")
    sent = _send_access_key_email(to_email, row.organization_name or "Organization", row.token_key)
    if not sent:
        raise HTTPException(
            status_code=503,
            detail="Email not sent. Configure SMTP_HOST, SMTP_USER, and SMTP_PASSWORD in your environment.",
        )
    return {"success": True, "message": f"Access key sent to {to_email}"}


# --- Admin: request access (public), login (real auth or access_key) ---

@app.post("/api/admin/request-access", summary="Request admin access (organization official email)")
async def api_admin_request_access(body: RequestAccessPayload, db: AsyncSession = Depends(get_db)):
    email = (body.official_email or "").strip().lower()
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Valid official email required")
    existing = (await db.execute(select(AdminRequestModel).where(AdminRequestModel.official_email == email, AdminRequestModel.status == "pending"))).scalars().first()
    if existing:
        return {"message": "A request for this email is already pending. You will be notified once approved."}
    req = AdminRequestModel(organization_name=(body.organization_name or "").strip() or "Organization", official_email=email, status="pending")
    db.add(req)
    await db.flush()
    return {"message": "Request submitted. You will receive credentials after approval by the CRM provider."}


async def _validate_access_key(access_key: str) -> Optional[dict]:
    """Validate access key against owner DB or owner API. Returns { organization_name, official_email } or None."""
    key = (access_key or "").strip()
    if not key:
        return None
    if owner_engine and OwnerSessionLocal:
        async with OwnerSessionLocal() as session:
            result = await session.execute(select(AccessTokenModel).where(AccessTokenModel.token_key == key))
            row = result.scalar_one_or_none()
            if row:
                return {"organization_name": row.organization_name, "official_email": row.official_email}
            return None
    if OWNER_VALIDATION_API_URL:
        try:
            import httpx
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.post(
                    f"{OWNER_VALIDATION_API_URL}/api/validate-access-key",
                    json={"access_key": key},
                )
                data = r.json() if r.status_code == 200 else {}
                if data.get("valid") and data.get("official_email"):
                    return {"organization_name": data.get("organization_name") or "Organization", "official_email": data["official_email"]}
        except Exception:
            pass
    return None


@app.post("/api/admin/login", summary="Admin panel login (email+password or access_key)")
async def api_admin_login(body: AdminLoginBody, db: AsyncSession = Depends(get_db)):
    # Access key flow: validate with owner DB/API, then create org+admin in org DB and return JWT
    if body.access_key and (body.access_key or "").strip():
        details = await _validate_access_key(body.access_key)
        if not details:
            raise HTTPException(status_code=401, detail="Invalid or expired access key")
        org_name = (details.get("organization_name") or "Organization").strip()
        official_email = (details.get("official_email") or "").strip().lower()
        if not official_email or "@" not in official_email:
            raise HTTPException(status_code=401, detail="Invalid access key data")
        # Create or get organization and admin user in org DB
        result = await db.execute(select(OrganizationModel).where(OrganizationModel.official_email == official_email).order_by(OrganizationModel.id.desc()))
        org = result.scalars().first()
        if not org:
            org = OrganizationModel(name=org_name, official_email=official_email, status="active")
            db.add(org)
            await db.flush()
        result = await db.execute(select(AdminUserModel).where(AdminUserModel.email == official_email))
        user = result.scalar_one_or_none()
        if not user:
            default_password = "ChangeMe123"
            user = AdminUserModel(
                organization_id=org.id,
                email=official_email,
                password_hash=hash_password(default_password),
                name=org_name,
                role="SUPER_ADMIN",
                is_active=True,
            )
            db.add(user)
            await db.flush()
        # Mark token as used in owner DB when this backend has owner DB (so master panel shows Used/Used at)
        if owner_engine and OwnerSessionLocal:
            try:
                async with OwnerSessionLocal() as owner_session:
                    res = await owner_session.execute(
                        select(AccessTokenModel).where(AccessTokenModel.token_key == (body.access_key or "").strip())
                    )
                    token_row = res.scalar_one_or_none()
                    if token_row:
                        token_row.is_used = True
                        token_row.used_at = datetime.utcnow()
                    await owner_session.commit()
            except Exception:
                pass  # don't fail login if mark-used fails
        token = create_access_token(user.email, user.id, "admin", organization_id=user.organization_id)
        return {
            "access_token": token,
            "token_type": "bearer",
            "user": {"id": user.id, "email": user.email, "name": user.name, "role": user.role, "organization_id": user.organization_id, "organization_name": org.name if org else None},
        }
    # Email + password flow
    if not body.email or not body.password:
        raise HTTPException(status_code=400, detail="Provide email and password, or access_key")
    result = await db.execute(select(AdminUserModel).where(AdminUserModel.email == body.email.strip().lower()))
    user = result.scalar_one_or_none()
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = create_access_token(user.email, user.id, "admin", organization_id=user.organization_id)
    org = (await db.execute(select(OrganizationModel).where(OrganizationModel.id == user.organization_id))).scalar_one_or_none()
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user.id, "email": user.email, "name": user.name, "role": user.role, "organization_id": user.organization_id, "organization_name": org.name if org else None},
    }


# --- Legacy routes (admin + backward compatibility) ---

@app.get("/", summary="Health / root")
async def root():
    return {"message": "Backend running", "status": "ok"}


@app.get("/api/config", summary="Public config (apiUrl, studentAppUrl) for frontends")
async def api_config():
    """Return URLs so landing can use correct student app URL when ports are auto-assigned."""
    return {"apiUrl": API_BASE_URL, "studentAppUrl": STUDENT_APP_URL}


def _normalize_phone(v) -> str:
    return "".join(c for c in str(v or "") if c.isdigit())[-10:]


async def _get_default_organization_id(db: AsyncSession) -> Optional[int]:
    """Resolve default organization for student self-registration / payments when no org context."""
    if DEFAULT_ORGANIZATION_ID is not None:
        return DEFAULT_ORGANIZATION_ID
    r = (await db.execute(select(OrganizationModel.id).order_by(OrganizationModel.id).limit(1))).scalars().first()
    return int(r) if r is not None else None


async def _ensure_default_organization(db: AsyncSession) -> Optional[int]:
    """If no organization exists, create a default one so landing/student registration can work. Returns org id."""
    existing = await _get_default_organization_id(db)
    if existing is not None:
        return existing
    default_org = OrganizationModel(
        name="Default Organization",
        official_email="admin@default.local",
        domain=None,
        status="active",
        subscription_status="active",
    )
    db.add(default_org)
    await db.flush()
    await db.refresh(default_org)
    return default_org.id


async def _resolve_organization_id_for_payment(
    db: AsyncSession, email: Optional[str] = None, phone: Optional[str] = None
) -> int:
    """Resolve organization_id for a payment from lead (by email/phone) or ensure default org exists."""
    if email and str(email).strip():
        try:
            lead = (await db.execute(
                select(LeadModel.organization_id).where(LeadModel.email == str(email).strip().lower()).order_by(LeadModel.id.desc()).limit(1)
            )).scalars().first()
            if lead and lead[0] is not None:
                return int(lead[0])
        except Exception:
            pass
    if phone:
        phone_clean = "".join(c for c in str(phone) if c.isdigit())[-10:]
        if len(phone_clean) == 10:
            try:
                # p_number may be BIGINT; use int (fits 10-digit) or cast in DB
                lead = (await db.execute(
                    select(LeadModel.organization_id).where(LeadModel.p_number == int(phone_clean)).order_by(LeadModel.id.desc()).limit(1)
                )).scalars().first()
                if lead and lead[0] is not None:
                    return int(lead[0])
            except Exception:
                pass
    # Always ensure an org exists (create default if none) so payment never fails for missing org
    return await _ensure_default_organization(db)


def _build_leads_response(rows, pay_result_all):
    """Shared logic: build lead list with payment status and assigned_to."""
    status_map = {}
    for p in pay_result_all:
        pe = (p.email or "").strip()
        pp = _normalize_phone(p.phone)
        for key in [(pe, pp), (pe, ""), ("", pp)]:
            if key not in status_map:
                status_map[key] = p.payment_status
    out = []
    for r, admin_name, admin_id in rows:
        d = lead_to_dict(r)
        pe = (r.email or "").strip()
        pp = _normalize_phone(r.p_number)
        d["paymentStatus"] = status_map.get((pe, pp)) or status_map.get((pe, "")) or status_map.get(("", pp)) or "pending"
        d["assignedTo"] = admin_name
        d["assignedToId"] = admin_id
        out.append(d)
    return out


@app.get("/api/admin/leads", summary="Get all leads (admin/telecaller only; requires auth)")
async def api_admin_leads(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
):
    """Returns leads for the admin's organization. Counsellor sees only assigned leads."""
    await _log_usage(db, "admin", admin["id"], "leads", "list", organization_id=admin.get("organization_id"))
    org_id = admin.get("organization_id")
    stmt = (
        select(LeadModel, AdminUserModel.name, AdminUserModel.id)
        .outerjoin(AdminUserModel, LeadModel.assigned_to == AdminUserModel.id)
        .order_by(LeadModel.id.desc())
    )
    if org_id is not None:
        stmt = stmt.where(LeadModel.organization_id == org_id)
    if admin.get("role") == "COUNSELLOR":
        stmt = stmt.where(LeadModel.assigned_to == admin["id"])
    result = await db.execute(stmt)
    rows = result.all()
    pay_q = select(PaymentApplication).order_by(PaymentApplication.id.desc())
    if org_id is not None:
        pay_q = pay_q.where(PaymentApplication.organization_id == org_id)
    pay_result = await db.execute(pay_q)
    all_pay = pay_result.scalars().all()
    return _build_leads_response(rows, all_pay)


@app.get("/api/admin/export-leads", summary="Export all leads to Excel (SUPER_ADMIN only)")
async def api_admin_export_leads(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
):
    """Generates and returns an Excel file with all leads for the admin's organization."""
    if admin.get("role") != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Only Super Admin can export leads")

    org_id = admin.get("organization_id")
    stmt = select(LeadModel).order_by(LeadModel.id.desc())
    if org_id is not None:
        stmt = stmt.where(LeadModel.organization_id == org_id)

    try:
        result = await db.execute(stmt)
        leads = result.scalars().all()

        data = []
        for i, row in enumerate(leads):
            data.append({
                "S.No": i + 1,
                "Applicant Full Name (As Per SSC)": row.student_name or "",
                "Email Address": row.email or "",
                "Mobile Number": row.p_number,
                "Campus": row.campus or "",
                "Program": row.program or "",
                "Specialization": row.specialization or ""
            })

        if not data:
            # Return a simple CSV if no data or handle as empty
            return Response(content="S.No,Name,Email,Mobile,Campus,Program,Specialization\n", media_type="text/csv")

        df = pd.DataFrame(data)
        output = io.BytesIO()
        
        try:
            # Use pandas with openpyxl engine to create Excel file in memory
            with pd.ExcelWriter(output, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="All Leads")
        except ImportError:
            # Fallback to CSV if openpyxl is missing
            csv_content = df.to_csv(index=False)
            return Response(
                content=csv_content,
                media_type="text/csv",
                headers={"Content-Disposition": "attachment; filename=leads.csv"}
            )

        output.seek(0)
        return Response(
            content=output.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=leads.xlsx"}
        )
    except Exception as e:
        import traceback
        logging.error(f"Export error: {str(e)}\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Export failed: {str(e)}")




@app.get("/get_leads", summary="Get all leads (legacy; requires admin auth)")
async def get_all_leads(
    db: AsyncSession = Depends(get_db),
    admin: Optional[dict] = Depends(get_current_admin_optional),
):
    """Legacy endpoint. Requires admin auth. Prefer /api/admin/leads. Scoped by organization; counsellor sees assigned only."""
    if not admin:
        raise HTTPException(status_code=401, detail="Authentication required")
    org_id = admin.get("organization_id")
    stmt = (
        select(LeadModel, AdminUserModel.name, AdminUserModel.id)
        .outerjoin(AdminUserModel, LeadModel.assigned_to == AdminUserModel.id)
        .order_by(LeadModel.id.desc())
    )
    if org_id is not None:
        stmt = stmt.where(LeadModel.organization_id == org_id)
    if admin.get("role") == "COUNSELLOR":
        stmt = stmt.where(LeadModel.assigned_to == admin["id"])
    result = await db.execute(stmt)
    rows = result.all()
    pay_result = await db.execute(select(PaymentApplication).order_by(PaymentApplication.id.desc()))
    all_pay = pay_result.scalars().all()
    return _build_leads_response(rows, all_pay)


@app.post("/post_oLead", summary="Post single lead (online; requires admin auth)")
async def post_o_lead(
    lead: Lead,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
):
    """Create one lead. Scoped to admin's organization."""
    data = lead.model_dump()
    org_id = admin.get("organization_id")
    if not org_id:
        raise HTTPException(status_code=403, detail="Organization context required")
    obj = LeadModel(
        organization_id=org_id,
        student_name=data.get("studentName") or "",
        p_number=data["pNumber"],
        email=(data.get("email") or "").strip(),
        program=data["program"],
        specialization=data["specialization"],
        campus=data["campus"],
        application_status=data.get("applicationStatus", "new"),
        call_status=data.get("callStatus", "pending"),
        lead_type="Online",
    )
    db.add(obj)
    await db.flush()
    await db.refresh(obj)
    return {"message": "Lead created successfully", "inserted_id": str(obj.id)}


@app.post("/bulk_leads", summary="Bulk upload leads from Excel/CSV (admin only)")
async def bulk_upload_leads(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
):
    """Bulk upload leads. Scoped to admin's organization. SUPER_ADMIN only."""
    if admin.get("role") != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Only Super Admin can upload bulk leads")
    org_id = admin.get("organization_id")
    if not org_id:
        raise HTTPException(status_code=403, detail="Organization context required")
    if not file.filename or not file.filename.lower().endswith((".xlsx", ".xls", ".csv")):
        raise HTTPException(status_code=400, detail="Upload proper Excel or CSV file")

    contents = await file.read()
    buffer = io.BytesIO(contents)

    if file.filename.lower().endswith((".xlsx", ".xls")):
        df = pd.read_excel(buffer)
    else:
        df = pd.read_csv(buffer)

    records = []
    skipped = 0

    for _, row in df.iterrows():
        phone = row.get("Phone Number") or row.get("phone") or row.get("Phone")
        if pd.isna(phone):
            skipped += 1
            continue
        phone_str = str(phone).split(".")[0].strip()
        if not phone_str.isdigit() or len(phone_str) != 10:
            skipped += 1
            continue
        records.append(LeadModel(
            organization_id=org_id,
            student_name=row.get("Student Name") or row.get("studentName") or "",
            p_number=int(phone_str),
            email=str(row.get("email", "") or ""),
            program=str(row.get("Program", "") or row.get("program", "")),
            specialization=str(row.get("Specialization", "") or row.get("specialization", "")),
            campus=str(row.get("Campus", "") or row.get("campus", "") or ""),
            application_status="new",
            call_status="Pending",
            lead_type="Offline",
        ))

    if records:
        db.add_all(records)
        await db.flush()
    return {
        "message": "Bulk upload processed",
        "Inserted count": len(records),
        "Skipped records": skipped,
    }


@app.post("/api/admin/assign-unassigned-leads", summary="Automatically assign unassigned leads equally among active counsellors")
async def api_admin_assign_unassigned_leads(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
):
    """
    SUPER_ADMIN only. Finds all unassigned leads in the same organization and distributes them
    equally among active counsellors/telecallers using Round Robin.
    """
    if admin.get("role") != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Only SUPER_ADMIN can trigger auto-assignment")

    org_id = admin.get("organization_id")
    if org_id is None:
        raise HTTPException(status_code=400, detail="Organization context missing")

    # 1. Fetch unassigned leads (assigned_to is NULL, scoped by org)
    leads_stmt = select(LeadModel).where(
        LeadModel.organization_id == org_id,
        LeadModel.assigned_to == None
    ).order_by(LeadModel.id.asc())
    
    leads_result = await db.execute(leads_stmt)
    unassigned_leads = leads_result.scalars().all()

    if not unassigned_leads:
        return {"success": True, "message": "No unassigned leads found.", "assigned_count": 0}

    # 2. Fetch active counsellors/telecallers
    counsellors_stmt = select(AdminUserModel).where(
        AdminUserModel.organization_id == org_id,
        AdminUserModel.role.in_(["COUNSELLOR", "TELECALLER"]),
        AdminUserModel.is_active == True
    ).order_by(AdminUserModel.id.asc())
    
    counsellors_result = await db.execute(counsellors_stmt)
    active_counsellors = counsellors_result.scalars().all()

    if not active_counsellors:
        raise HTTPException(status_code=400, detail="No active counsellors available for assignment.")

    # 3. Assignment logic (Round Robin)
    now = datetime.utcnow()
    assigned_count = 0
    
    for i, lead in enumerate(unassigned_leads):
        counsellor = active_counsellors[i % len(active_counsellors)]
        lead.assigned_to = counsellor.id
        lead.assigned_at = now
        lead.assignment_type = "auto"
        assigned_count += 1

    # Log the action
    await _log_usage(
        db,
        "admin",
        admin["id"],
        "leads",
        "auto-assign",
        organization_id=org_id,
        metadata_json=json.dumps({"assigned_count": assigned_count})
    )

    await db.commit()

    return {
        "success": True,
        "message": f"{assigned_count} leads successfully assigned.",
        "assigned_count": assigned_count
    }


@app.get("/getlead/{lead_id}", summary="Get lead by ID")
async def get_lead(
    lead_id: str,
    db: AsyncSession = Depends(get_db),
    admin: Optional[dict] = Depends(get_current_admin_optional),
):
    try:
        lid = int(lead_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid lead ID")
    result = await db.execute(select(LeadModel).where(LeadModel.id == lid))
    row = result.scalar_one_or_none()
    if not row:
        return {"error": "Lead not found"}
    if admin:
        if admin.get("organization_id") is not None and row.organization_id != admin["organization_id"]:
            return {"error": "Lead not found"}
        if admin.get("role") == "COUNSELLOR" and row.assigned_to != admin["id"]:
            return {"error": "Lead not found"}
    d = lead_to_dict(row)
    pe = (row.email or "").strip()
    pp = _normalize_phone(row.p_number)
    pay_result = await db.execute(
        select(PaymentApplication)
        .where(
            or_(
                PaymentApplication.email == pe,
                PaymentApplication.phone == pp,
            )
        )
        .order_by(PaymentApplication.id.desc())
    )
    latest = pay_result.scalars().first()
    d["paymentStatus"] = latest.payment_status if latest else "pending"
    if latest and latest.payment_data:
        try:
            pd = json.loads(latest.payment_data)
            if pd.get("couponCode"):
                d["couponUsed"] = pd["couponCode"]
            if pd.get("discountApplied") is not None:
                d["discountApplied"] = pd["discountApplied"]
        except Exception:
            pass
    return d


@app.post("/api/student/register", summary="Student registration (strict: one email, one phone); optional password")
async def api_student_register(body: StudentRegisterPayload, db: AsyncSession = Depends(get_db)):
    """Register with name, email, phone. Email and phone must be unique. Optional password for password-based login."""
    email = body.email.strip().lower()
    phone_digits = "".join(c for c in str(body.phone) if c.isdigit())[-10:]
    if len(phone_digits) != 10:
        raise HTTPException(status_code=400, detail="Phone must be exactly 10 digits")
    existing_email = (await db.execute(select(LeadModel).where(LeadModel.email == email).limit(1))).scalars().first()
    if existing_email:
        raise HTTPException(status_code=400, detail="This email is already registered. Use login or a different email.")
    existing_phone = (await db.execute(select(LeadModel).where(LeadModel.p_number == int(phone_digits)).limit(1))).scalars().first()
    if existing_phone:
        raise HTTPException(status_code=400, detail="This phone number is already registered. Use login or a different number.")
    password_hash = None
    if body.password and str(body.password).strip():
        password_hash = hash_password(body.password.strip())
    default_org_id = await _get_default_organization_id(db)
    lead = LeadModel(
        organization_id=default_org_id,
        student_name=body.name.strip(),
        email=email,
        p_number=int(phone_digits),
        program=(body.program or "").strip(),
        specialization=(body.specialization or "").strip(),
        campus=(body.campus or "").strip(),
        application_status="new",
        call_status="pending",
        lead_type="Online",
        password_hash=password_hash,
    )
    db.add(lead)
    await db.flush()
    return {"message": "Registration successful", "user": {"name": lead.student_name, "email": lead.email, "phone": str(lead.p_number)}}


@app.post("/api/landing/lead", summary="Public lead capture from landing page (no auth)")
async def api_landing_lead(lead: Lead, db: AsyncSession = Depends(get_db)):
    """Create a lead from the main landing page. Uses default organization. No authentication required."""
    print("DEBUG: api_landing_lead called")
    data = lead.model_dump()
    print(f"DEBUG: Payload: {data}")
    email = (data.get("email") or "").strip().lower()
    p_number = data["pNumber"]
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Valid email is required")
    phone_digits = "".join(c for c in str(p_number) if c.isdigit())[-10:]
    if len(phone_digits) != 10:
        raise HTTPException(status_code=400, detail="Phone must be 10 digits")
    existing_email = (await db.execute(select(LeadModel).where(LeadModel.email == email).limit(1))).scalars().first()
    if existing_email:
        raise HTTPException(status_code=400, detail="This email is already registered. Use login or a different email.")
    existing_phone = (await db.execute(select(LeadModel).where(LeadModel.p_number == int(phone_digits)).limit(1))).scalars().first()
    if existing_phone:
        raise HTTPException(status_code=400, detail="This phone number is already registered. Use login or a different number.")
    default_org_id = await _ensure_default_organization(db)
    if not default_org_id:
        raise HTTPException(status_code=503, detail="Service not configured. Please try again later.")
    obj = LeadModel(
        organization_id=default_org_id,
        student_name=data.get("studentName") or "",
        p_number=int(phone_digits),
        email=email,
        program=(data.get("program") or "").strip(),
        specialization=(data.get("specialization") or "").strip(),
        campus=(data.get("campus") or "").strip(),
        application_status=data.get("applicationStatus", "new"),
        call_status=data.get("callStatus", "pending"),
        lead_type="Online",
    )
    db.add(obj)
    await db.flush()
    await db.refresh(obj)
    print(f"DEBUG: Lead saved with ID: {obj.id}")
    return {"message": "Lead captured successfully", "inserted_id": str(obj.id)}


@app.post("/api/student/login", summary="Student login with password (same email or phone as registration)")
async def api_student_login(body: StudentLoginPasswordPayload, db: AsyncSession = Depends(get_db)):
    """Login with email or 10-digit phone and password. Email/phone must match a registered lead with password set."""
    login_id = (body.login_id or "").strip()
    if not login_id or not body.password:
        raise HTTPException(status_code=400, detail="login_id and password are required")
    if "@" in login_id:
        result = await db.execute(select(LeadModel).where(LeadModel.email == login_id.lower()).order_by(LeadModel.id.desc()).limit(1))
    else:
        phone_digits = "".join(c for c in login_id if c.isdigit())[-10:]
        if len(phone_digits) != 10:
            raise HTTPException(status_code=400, detail="Phone must be 10 digits")
        result = await db.execute(select(LeadModel).where(LeadModel.p_number == int(phone_digits)).order_by(LeadModel.id.desc()).limit(1))
    lead = result.scalars().first()
    if not lead or not lead.password_hash:
        raise HTTPException(status_code=401, detail="Invalid login or no password set. Register with a password or use OTP login.")
    if not verify_password(body.password, lead.password_hash):
        raise HTTPException(status_code=401, detail="Invalid password")
    return {
        "user": {"name": lead.student_name, "email": lead.email or "", "phone": str(lead.p_number) if lead.p_number else ""},
        "message": "Login successful",
    }


@app.patch("/api/leads/{lead_id:int}/contact", summary="Record contact channel (telecall/whatsapp/sms/email) for a lead")
async def api_lead_contact(
    lead_id: int,
    body: LeadContactChannelPayload,
    db: AsyncSession = Depends(get_db),
    admin: Optional[dict] = Depends(get_current_admin_optional),
):
    """Update the given contact channel timestamp for the lead. Requires admin auth."""
    if not admin:
        raise HTTPException(status_code=401, detail="Admin authentication required")
    result = await db.execute(select(LeadModel).where(LeadModel.id == lead_id))
    lead = result.scalar_one_or_none()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    now = datetime.utcnow()
    if body.channel == "telecall":
        lead.telecall_at = now
    elif body.channel == "whatsapp":
        lead.whatsapp_at = now
    elif body.channel == "sms":
        lead.sms_at = now
    elif body.channel == "email":
        lead.email_at = now
    await db.flush()
    return {"message": f"{body.channel} contact recorded", "lead_id": lead_id}


@app.get("/payments_all", summary="Get all payments")
async def get_all_payments(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(PaymentModel).order_by(PaymentModel.id.desc()))
    rows = result.scalars().all()
    return [payment_to_dict(r) for r in rows]


paySuccessUrl = "/payments_success"
payFailUrl = "/payments_fail"


@app.post("/payments_gateway", summary="Payment gateway (legacy)")
async def payments_gateway(payment: Payment, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(PaymentModel).where(PaymentModel.txid == payment.txid))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Transaction already exists")
    data = payment.model_dump()
    obj = PaymentModel(
        key=data.get("key"),
        txid=payment.txid,
        amount=payment.amount,
        product_info=data.get("productInfo"),
        first_name=data.get("firstName"),
        email=data.get("email"),
        phone=data.get("phone"),
        last_name=data.get("lastName"),
        surl=paySuccessUrl,
        furl=payFailUrl,
        hashed=data.get("hashed"),
        addr1=data.get("addr1"),
        city=data.get("city"),
        state=data.get("state"),
        country=data.get("country"),
        custom_note=data.get("customNote"),
    )
    db.add(obj)
    await db.flush()
    return {
        "message": "Payment stored successfully",
        "inserted_id": str(obj.id),
        "surl": paySuccessUrl,
        "furl": payFailUrl,
    }


@app.get("/payments_success", summary="Successful payments list")
async def get_success_payments(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(PaymentModel).order_by(PaymentModel.id.desc()))
    rows = result.scalars().all()
    return [payment_to_dict(r) for r in rows]


@app.post("/exam_schduler", summary="Exam scheduler (legacy; typo kept for compatibility)")
@app.post("/exam_scheduler", summary="Exam scheduler")
async def exam_scheduler_def(schedule: ExamSchedule, db: AsyncSession = Depends(get_db)):
    obj = ExamScheduleModel(
        stu_id=schedule.stuId,
        e_date=schedule.eDate,
        slot=schedule.slot,
    )
    db.add(obj)
    await db.flush()
    await db.refresh(obj)
    return {"message": "Exam scheduled", "id": str(obj.id)}


@app.post("/personal_info", summary="Personal information")
async def post_personal_info(info: PersonalInfo, db: AsyncSession = Depends(get_db)):
    for ph, label in [(info.studentPh, "Student"), (info.parentPh, "Parent")]:
        if ph is None or len(str(ph)) != 10:
            raise HTTPException(status_code=400, detail=f"Invalid {label} phone number")
    obj = PersonalInfoModel(
        first_name=info.firstName,
        last_name=info.lastName,
        dob=info.dob,
        gender=info.gender,
        email=info.email,
        student_ph=info.studentPh,
        parent_ph=info.parentPh,
        category=info.category,
    )
    # Auto-assign
    await _auto_assign_lead(db, obj)
    
    db.add(obj)
    await db.flush()
    return {"message": "Personal Info saved", "id": str(obj.id)}


@app.post("/per_addr", summary="Permanent address")
async def post_per_addr(peraddr: PermanentAddress, db: AsyncSession = Depends(get_db)):
    pcode = peraddr.pincode
    if pcode is None or len(str(pcode)) != 6:
        raise HTTPException(status_code=400, detail="Invalid pincode (must be 6 digits)")
    obj = PermanentAddressModel(
        straddr=peraddr.straddr,
        state=peraddr.state,
        city=peraddr.city,
        pincode=peraddr.pincode,
        country=peraddr.country,
    )
    db.add(obj)
    await db.flush()
    return {"message": "Address saved", "id": str(obj.id)}


@app.post("/sEducation", summary="Secondary education")
async def post_secondary_education(seduc: SecEducation, db: AsyncSession = Depends(get_db)):
    obj = SecEducationModel(
        school_name=seduc.schoolName,
        board=seduc.board,
        cgpa=seduc.cgpa,
        yop=seduc.yop,
    )
    db.add(obj)
    await db.flush()
    return {"message": "Secondary Education inserted", "id": str(obj.id)}


@app.post("/interupload", summary="Inter/Diploma education")
async def post_inter_diploma(int_dip: InterDiploma, db: AsyncSession = Depends(get_db)):
    obj = InterDiplomaModel(
        col_name=int_dip.colName,
        board=int_dip.board,
        stream=int_dip.stream,
        hallno=int_dip.hallno,
        t_marks=int_dip.tMarks,
        percentage=int_dip.percentage,
    )
    db.add(obj)
    await db.flush()
    return {"message": "Inter/Diploma inserted", "id": str(obj.id)}


async def _upload_to_s3(file: UploadFile, key: str) -> Optional[str]:
    """Uploads a file to S3 and returns the public URL or file identifier."""
    if not USE_S3 or not AWS_ACCESS_KEY_ID:
        return None
    try:
        s3 = boto3.client(
            "s3",
            aws_access_key_id=AWS_ACCESS_KEY_ID,
            aws_secret_access_key=AWS_SECRET_ACCESS_KEY,
            region_name=AWS_REGION,
        )
        content = await file.read()
        # Reset file pointer for any subsequent reads if needed, though here we've already read it.
        # But wait, if we read it here, we shouldn't read it again elsewhere.
        
        file_extension = file.filename.split(".")[-1] if "." in file.filename else ""
        s3_key = f"documents/{uuid.uuid4()}.{file_extension}"
        
        s3.put_object(
            Bucket=AWS_S3_BUCKET_NAME,
            Key=s3_key,
            Body=content,
            ContentType=file.content_type or "application/octet-stream",
        )
        
        # Return the S3 path or URL. If bucket is public, we can return the full URL.
        return f"https://{AWS_S3_BUCKET_NAME}.s3.{AWS_REGION}.amazonaws.com/{s3_key}"
    except Exception as e:
        print(f"S3 Upload Error: {e}")
        return None


@app.post("/upload_documents", summary="Upload education documents")
async def upload_documents(
    image1: Optional[UploadFile] = File(None),
    image2: Optional[UploadFile] = File(None),
    pdf1: Optional[UploadFile] = File(None),
    pdf2: Optional[UploadFile] = File(None),
    pdf3: Optional[UploadFile] = File(None),
    db: AsyncSession = Depends(get_db),
):
    batch_id = str(uuid.uuid4())
    files = [
        ("image1", image1),
        ("image2", image2),
        ("pdf1", pdf1),
        ("pdf2", pdf2),
        ("pdf3", pdf3),
    ]
    uploaded = {}
    for key, f in files:
        if not f or not f.filename:
            continue
            
        s3_url = await _upload_to_s3(f, key)
        # If S3 upload failed or is disabled, we might fallback to DB or error out.
        # For now, if USE_S3 is true but upload fails, we'll log it and store only in DB if possible.
        
        # If we didn't use S3, we need the content for DB
        content = None
        if not s3_url:
            await f.seek(0)
            content = await f.read()

        obj = DocumentUploadModel(
            file_key=key,
            filename=f.filename,
            content_type=f.content_type or "application/octet-stream",
            data=content,
            s3_url=s3_url,
            upload_batch_id=batch_id,
        )
        db.add(obj)
        await db.flush()
        uploaded[key] = str(obj.id)
    return {"message": "Documents uploaded successfully", "files": uploaded}


@app.post("/api/upload_single_document", summary="Upload a single document")
async def api_upload_single_document(
    file: UploadFile = File(...),
    file_key: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    # Try S3 first
    s3_url = await _upload_to_s3(file, file_key)
    
    content = None
    if not s3_url:
        # Fallback/Default: read into memory for DB storage
        await file.seek(0)
        content = await file.read()

    batch_id = str(uuid.uuid4())
    obj = DocumentUploadModel(
        file_key=file_key,
        filename=file.filename,
        content_type=file.content_type or "application/octet-stream",
        data=content,
        s3_url=s3_url,
        upload_batch_id=batch_id,
    )
    db.add(obj)
    await db.commit()
    await db.refresh(obj)
    return {"message": "Uploaded successfully", "id": str(obj.id), "filename": file.filename, "s3_url": s3_url}



# --- /api/* routes (student app) ---

@app.get("/api/payments/", summary="Get payment by transaction ID")
async def api_get_payments(
    transactionId: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    if not transactionId:
        return {"records": []}
    # Prefer payment_applications for student flow
    result = await db.execute(
        select(PaymentApplication).where(
            PaymentApplication.transaction_id == transactionId,
            PaymentApplication.payment_status == "completed",
        )
    )
    row = result.scalar_one_or_none()
    if row:
        payment_data = json.loads(row.payment_data) if row.payment_data else {}
        if not payment_data:
            payment_data = {
                "transactionId": row.transaction_id,
                "paymentStatus": row.payment_status,
                "paymentAmount": row.amount,
                "paymentMethod": row.payment_method,
            }
        return {"records": [{"payment_data": payment_data}]}
    # Fallback: legacy payments_all by txid
    result2 = await db.execute(select(PaymentModel).where(PaymentModel.txid == transactionId))
    leg = result2.scalar_one_or_none()
    if leg:
        return {"records": [{"payment_data": {"transactionId": leg.txid, "paymentStatus": "completed", "paymentAmount": leg.amount}}]}
    return {"records": []}


@app.post("/api/payment-application/", summary="Record payment attempt or completion")
async def api_payment_application(body: PaymentApplicationCreate, db: AsyncSession = Depends(get_db)):
    """Transaction ID is bound to phone and name. Duplicate transaction_id or second completed payment for same phone is rejected."""
    payload = body.model_dump()
    txn_id = (payload["transactionId"] or "").strip()
    phone_norm = (payload.get("phone") or "").strip()
    name_norm = (payload.get("name") or "").strip()
    if not txn_id:
        raise HTTPException(status_code=400, detail="transactionId is required")
    # Reject duplicate transaction ID (avoid duplicate transactions)
    existing_txn = (await db.execute(select(PaymentApplication).where(PaymentApplication.transaction_id == txn_id))).scalar_one_or_none()
    if existing_txn:
        raise HTTPException(status_code=400, detail="Duplicate transaction ID. This payment has already been recorded.")
    # Reject if this phone already has a completed payment (one successful payment per phone)
    if phone_norm and len(phone_norm) >= 10:
        phone_digits = "".join(c for c in phone_norm if c.isdigit())[-10:]
        if phone_digits == "9999999999":
            raise HTTPException(status_code=400, detail="Please use your registered phone number; placeholder is not allowed.")
        existing_completed = (await db.execute(
            select(PaymentApplication).where(
                PaymentApplication.phone == phone_digits,
                PaymentApplication.payment_status == "completed",
            )
        )).scalars().first()
        if existing_completed:
            raise HTTPException(status_code=400, detail="A completed payment already exists for this phone number. Duplicate payments are not allowed.")
    pay_data = {
        "transactionId": txn_id,
        "paymentStatus": payload["paymentStatus"],
        "paymentAmount": payload.get("amount"),
        "paymentMethod": payload.get("paymentMethod"),
        "phone": phone_norm,
        "name": name_norm,
        "email": payload.get("email"),
    }
    if payload.get("coupon_code"):
        pay_data["couponCode"] = payload["coupon_code"]
    if payload.get("discount_applied") is not None:
        pay_data["discountApplied"] = payload["discount_applied"]
    payment_data = json.dumps(pay_data)
    org_id = await _resolve_organization_id_for_payment(db, email=payload.get("email"), phone=phone_norm or payload.get("phone"))
    obj = PaymentApplication(
        organization_id=org_id,
        phone=phone_norm or payload.get("phone"),
        email=payload.get("email"),
        name=name_norm or payload.get("name"),
        amount=payload.get("amount"),
        transaction_id=txn_id,
        payment_status=payload.get("paymentStatus", "attempted"),
        payment_method=payload.get("paymentMethod"),
        payment_data=payment_data,
    )
    db.add(obj)
    await db.flush()
    return {"message": "Recorded", "id": obj.id}


@app.post("/api/step/{step_name}/", summary="Cache step data")
async def api_step_post(step_name: str, payload: StepCachePayload, db: AsyncSession = Depends(get_db)):
    log = logging.getLogger(__name__)
    try:
        data_str = "{}"
        if payload.data is not None:
            if isinstance(payload.data, dict):
                try:
                    data_str = json.dumps(payload.data, default=str)
                except (TypeError, ValueError) as e:
                    log.warning("Step cache json.dumps failed for step %s: %s", step_name, e)
            else:
                data_str = json.dumps({"data": str(payload.data)}, default=str)
        session_id = (payload.session_id or "")[:255]
        user_id = (payload.user_id or "")[:255]
        result = await db.execute(
            select(StepCacheModel)
            .where(
                StepCacheModel.session_id == session_id,
                StepCacheModel.step == step_name,
            )
            .order_by(StepCacheModel.updated_at.desc())
            .limit(1)
        )
        existing = result.scalars().first()
        if existing:
            existing.data = data_str
            existing.updated_at = datetime.utcnow()
            await db.flush()
            return {"message": "Updated", "id": existing.id}
        obj = StepCacheModel(
            session_id=session_id,
            user_id=user_id,
            step=step_name,
            data=data_str,
        )
        db.add(obj)
        await db.flush()
        return {"message": "Saved", "id": obj.id}
    except HTTPException:
        raise
    except Exception as e:
        log.exception("Step cache POST failed for step %s: %s", step_name, e)
        raise HTTPException(status_code=500, detail=f"Step cache save failed: {str(e)}")


@app.get("/api/step/cache/", summary="Get cached steps for user")
async def api_step_cache_get(
    user_id: Optional[str] = Query(None),
    session_id: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    # Return structure expected by student ApplicationForm: cached_applications
    q = select(StepCacheModel).order_by(StepCacheModel.updated_at.desc())
    # Filter: prefer session_id, else user_id
    if session_id:
        q = q.where(StepCacheModel.session_id == session_id)
    elif user_id:
        q = q.where(StepCacheModel.user_id == user_id)
    result = await db.execute(q)
    rows = result.scalars().all()
    # Group by session_id
    by_session: dict = {}
    for r in rows:
        sid = r.session_id
        if sid not in by_session:
            by_session[sid] = {"session_id": sid, "steps": {}, "user_id": r.user_id}
        try:
            by_session[sid]["steps"][r.step] = json.loads(r.data) if r.data else {}
        except Exception:
            by_session[sid]["steps"][r.step] = {}
    applications = list(by_session.values())
    return {"cached_applications": applications}


# --- OTP: store in DB, send to email via SMTP (phone: store only until SMS API available) ---
def _generate_otp(length: int = 6) -> str:
    return "".join(random.choices(string.digits, k=length))


def _send_otp_email(to_email: str, code: str) -> bool:
    """Send a branded HTML OTP email via Google SMTP (or any SMTP provider).
    Configure SMTP_HOST, SMTP_USER, SMTP_PASSWORD, SMTP_FROM in .env.
    Returns True on success, False if SMTP is not configured or fails.
    """
    if not SMTP_HOST or not SMTP_USER or not SMTP_PASSWORD:
        logger.warning("SMTP not configured – OTP email not sent. Set SMTP_* in .env.")
        return False
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = "Your OTP – Vignan University Admissions"
        msg["From"]    = f"Vignan Admissions <{SMTP_FROM or SMTP_USER}>"
        msg["To"]      = to_email

        # ── Plain text fallback ────────────────────────────────────────────
        plain = (
            f"Your Vignan Admissions OTP is: {code}\n"
            f"Valid for {OTP_EXPIRY_MINUTES} minutes.\n"
            "Do not share this code with anyone.\n\n"
            "If you did not request this, please ignore this email.\n"
            "– Vignan University Admissions Team"
        )

        # ── Rich HTML email ────────────────────────────────────────────────
        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
  <title>Vignan OTP</title>
</head>
<body style="margin:0;padding:0;background:#f1f5f9;font-family:Inter,Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#f1f5f9;padding:40px 16px;">
    <tr><td align="center">
      <table width="540" cellpadding="0" cellspacing="0" style="background:#fff;border-radius:16px;overflow:hidden;box-shadow:0 4px 24px rgba(0,0,0,0.08);">

        <!-- Header -->
        <tr>
          <td style="background:linear-gradient(135deg,#1e3a8a 0%,#1d4ed8 100%);padding:32px 40px;text-align:center;">
            <h1 style="margin:0;color:#fff;font-size:22px;font-weight:800;letter-spacing:-0.5px;">
              Vignan University
            </h1>
            <p style="margin:6px 0 0;color:#bfdbfe;font-size:13px;font-weight:500;">
              Student Admissions Portal
            </p>
          </td>
        </tr>

        <!-- Body -->
        <tr>
          <td style="padding:40px 40px 32px;">
            <p style="margin:0 0 8px;color:#64748b;font-size:13px;font-weight:600;text-transform:uppercase;letter-spacing:0.08em;">
              One-Time Password
            </p>
            <p style="margin:0 0 28px;color:#0f172a;font-size:16px;line-height:1.6;">
              Use the code below to verify your identity and log in to the
              Vignan Admissions Portal.
            </p>

            <!-- OTP Box -->
            <div style="background:#eff6ff;border:2px solid #bfdbfe;border-radius:12px;padding:28px;text-align:center;margin-bottom:28px;">
              <p style="margin:0 0 8px;color:#3b82f6;font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.15em;">
                Your OTP
              </p>
              <p style="margin:0;color:#1e3a8a;font-size:44px;font-weight:900;letter-spacing:12px;font-family:'Courier New',monospace;">
                {code}
              </p>
              <p style="margin:12px 0 0;color:#64748b;font-size:12px;font-weight:500;">
                ⏱ Expires in <strong>{OTP_EXPIRY_MINUTES} minutes</strong>
              </p>
            </div>

            <!-- Security note -->
            <div style="background:#fef9c3;border-left:4px solid #f59e0b;border-radius:6px;padding:14px 16px;margin-bottom:24px;">
              <p style="margin:0;color:#92400e;font-size:13px;font-weight:600;">
                🔒 Security Notice
              </p>
              <p style="margin:4px 0 0;color:#92400e;font-size:12px;line-height:1.5;">
                Vignan staff will <strong>never</strong> ask you for this OTP.
                Do not share it with anyone.
              </p>
            </div>

            <p style="margin:0;color:#94a3b8;font-size:12px;line-height:1.6;">
              If you did not request this code, please ignore this email.
              Your account remains secure.
            </p>
          </td>
        </tr>

        <!-- Footer -->
        <tr>
          <td style="background:#f8fafc;border-top:1px solid #e2e8f0;padding:20px 40px;text-align:center;">
            <p style="margin:0;color:#94a3b8;font-size:11px;line-height:1.6;">
              © 2026 Vignan University &nbsp;|&nbsp; Admissions Office<br/>
              Vadlamudi, Guntur District, Andhra Pradesh – 522 213
            </p>
          </td>
        </tr>

      </table>
    </td></tr>
  </table>
</body>
</html>"""

        msg.attach(MIMEText(plain, "plain"))
        msg.attach(MIMEText(html, "html"))

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
            if SMTP_USE_TLS:
                server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(msg["From"], to_email, msg.as_string())

        logger.warning("[OTP email] Sent to %s", to_email)
        return True

    except Exception as e:
        logger.error("[OTP email] Failed to send to %s: %s", to_email, e)
        return False




@app.post("/api/otp/send", summary="Send OTP (this backend only; no Django). Stored in DB; phone via Jio SMS, email via SMTP.")
async def api_otp_send(body: OtpSendRequest, db: AsyncSession = Depends(get_db)):
    if body.type == "email" and not body.email:
        raise HTTPException(status_code=400, detail="Email required for email OTP")
    if body.type == "phone" and not body.phone:
        raise HTTPException(status_code=400, detail="Phone required for phone OTP")
    email = (body.email or "").strip() if body.type == "email" else None
    phone = (body.phone or "").strip().replace(" ", "")[-10:] if body.type == "phone" and body.phone else None
    if body.type == "email" and (not email or "@" not in email):
        raise HTTPException(status_code=400, detail="Valid email required")
    if body.type == "phone" and (not phone or len(phone) != 10 or not phone.isdigit()):
        raise HTTPException(status_code=400, detail="Valid 10-digit phone required")
    code = _generate_otp(6)
    expires_at = datetime.utcnow() + timedelta(minutes=OTP_EXPIRY_MINUTES)
    # Delete any existing OTP for this email/phone
    if email:
        for row in (await db.execute(select(OtpStoreModel).where(OtpStoreModel.email == email))).scalars().all():
            await db.delete(row)
    if phone:
        for row in (await db.execute(select(OtpStoreModel).where(OtpStoreModel.phone == phone))).scalars().all():
            await db.delete(row)
    await db.flush()
    obj = OtpStoreModel(email=email, phone=phone, code=code, expires_at=expires_at)
    db.add(obj)
    await db.flush()
    sent = False
    if body.type == "email" and email:
        sent = _send_otp_email(email, code)
    if body.type == "phone" and phone:
        sent = send_sms_otp(phone, code)  # Jio Jiocx API (live); configure JIO_SMS_* in env
    msg = "OTP sent to your email." if (body.type == "email" and sent) else (
        "OTP sent to your mobile." if (body.type == "phone" and sent) else (
            "OTP sent (check your email)." if body.type == "email" else "OTP sent to your mobile."
        )
    )
    if body.type == "email" and not sent:
        msg = "OTP stored; email not sent (SMTP not configured). Set SMTP_* env vars for live email."
    # TESTING: When Jio SMS not configured, OTP is still stored in DB. Uncomment demo in api_otp_verify to accept 123456.
    return {"success": True, "message": msg}


@app.post("/api/otp/verify", summary="Verify OTP against this backend DB only (no Django).")
async def api_otp_verify(body: OtpVerifyRequest, db: AsyncSession = Depends(get_db)):
    code = (body.code or "").strip().replace(" ", "")[:6]
    if not code:
        raise HTTPException(status_code=400, detail="Enter OTP")
    email = (body.email or "").strip() if body.email else None
    phone = "".join(c for c in str(body.phone or "") if c.isdigit())[-10:] if body.phone else None
    if not email and not phone:
        raise HTTPException(status_code=400, detail="Email or phone required")
    if phone and len(phone) != 10:
        phone = "".join(c for c in str(body.phone or "") if c.isdigit())[-10:]
    # Look up stored OTP
    if email:
        result = await db.execute(select(OtpStoreModel).where(OtpStoreModel.email == email).order_by(OtpStoreModel.created_at.desc()))
    else:
        result = await db.execute(select(OtpStoreModel).where(OtpStoreModel.phone == phone).order_by(OtpStoreModel.created_at.desc()))
    row = result.scalars().first()
    if row and row.code == code and row.expires_at > datetime.utcnow():
        await db.delete(row)
        await db.flush()
        return {"success": True, "message": "Verified"}
    
    
    raise HTTPException(status_code=400, detail="Invalid or expired OTP")


# --- Forgot password: request OTP (only if user exists), then reset with OTP; password updated in DB ---
@app.post("/api/auth/forgot-password/request", summary="Request OTP to reset password (student: email or phone; admin/master: email)")
async def api_forgot_password_request(body: ForgotPasswordRequest, db: AsyncSession = Depends(get_db)):
    """If the account exists, OTP is stored and sent (email). Use same OTP verify as login; then call reset with new password."""
    email = (body.email or "").strip().lower() if body.type == "email" else None
    phone = "".join(c for c in str(body.phone or "") if c.isdigit())[-10:] if body.type == "phone" and body.phone else None
    if body.user_type == "student":
        if body.type == "email" and not email:
            raise HTTPException(status_code=400, detail="Valid email required")
        if body.type == "phone" and (not phone or len(phone) != 10):
            raise HTTPException(status_code=400, detail="Valid 10-digit phone required")
        if body.type == "email":
            r = await db.execute(select(LeadModel).where(LeadModel.email == email).limit(1))
        else:
            r = await db.execute(select(LeadModel).where(LeadModel.p_number == int(phone)).limit(1))
        user_exists = r.scalars().first() is not None
    elif body.user_type == "admin":
        if not email or "@" not in email:
            raise HTTPException(status_code=400, detail="Valid email required")
        r = await db.execute(select(AdminUserModel).where(AdminUserModel.email == email).limit(1))
        user_exists = r.scalars().first() is not None
    else:  # master
        if not email or "@" not in email:
            raise HTTPException(status_code=400, detail="Valid email required")
        if OWNER_DATABASE_URL and OwnerSessionLocal:
            async with OwnerSessionLocal() as owner_session:
                r = await owner_session.execute(select(OwnerMasterUser).where(OwnerMasterUser.email == email).limit(1))
                user_exists = r.scalars().first() is not None
        else:
            r = await db.execute(select(MasterUserModel).where(MasterUserModel.email == email).limit(1))
            user_exists = r.scalars().first() is not None
    if not user_exists:
        return {"success": True, "message": "If this account exists, you will receive an OTP."}
    otp_email = email if body.type == "email" else None
    otp_phone = phone if body.type == "phone" else None
    code = _generate_otp(6)
    expires_at = datetime.utcnow() + timedelta(minutes=OTP_EXPIRY_MINUTES)
    if otp_email:
        for row in (await db.execute(select(OtpStoreModel).where(OtpStoreModel.email == otp_email))).scalars().all():
            await db.delete(row)
    if otp_phone:
        for row in (await db.execute(select(OtpStoreModel).where(OtpStoreModel.phone == otp_phone))).scalars().all():
            await db.delete(row)
    await db.flush()
    obj = OtpStoreModel(email=otp_email, phone=otp_phone, code=code, expires_at=expires_at)
    db.add(obj)
    await db.flush()
    sent_email = _send_otp_email(otp_email, code) if otp_email else False
    sent_sms = send_sms_otp(otp_phone, code) if otp_phone else False  # Jio Jiocx (live)
    msg = "OTP sent to your email." if (otp_email and sent_email) else (
        "OTP sent to your mobile." if (otp_phone and sent_sms) else (
            "OTP sent (check your email)." if otp_email else "OTP sent to your mobile."
        )
    )
    # TESTING: If SMS/email not configured, OTP is stored; uncomment demo in forgot-password/reset to accept 123456.
    return {"success": True, "message": msg}


@app.post("/api/auth/forgot-password/reset", summary="Verify OTP and set new password; password updated in DB")
async def api_forgot_password_reset(body: ForgotPasswordReset, db: AsyncSession = Depends(get_db)):
    """Verify OTP then update password for the user. All changes persisted to database."""
    code = (body.code or "").strip().replace(" ", "")[:6]
    email = (body.email or "").strip().lower() if body.type == "email" else None
    phone = "".join(c for c in str(body.phone or "") if c.isdigit())[-10:] if body.type == "phone" and body.phone else None
    if not code:
        raise HTTPException(status_code=400, detail="OTP is required")
    if body.type == "email" and (not email or "@" not in email):
        raise HTTPException(status_code=400, detail="Valid email required")
    if body.type == "phone" and (not phone or len(phone) != 10):
        raise HTTPException(status_code=400, detail="Valid 10-digit phone required")
    if body.new_password != body.confirm_password:
        raise HTTPException(status_code=400, detail="New password and confirm password must match")
    if len(body.new_password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    if email:
        result = await db.execute(select(OtpStoreModel).where(OtpStoreModel.email == email).order_by(OtpStoreModel.created_at.desc()))
    else:
        result = await db.execute(select(OtpStoreModel).where(OtpStoreModel.phone == phone).order_by(OtpStoreModel.created_at.desc()))
    row = result.scalars().first()
    if row and row.code == code and row.expires_at > datetime.utcnow():
        await db.delete(row)
        await db.flush()
    # ---------- TESTING: Uncomment below to accept demo OTP 123456 when SMS/email not configured ----------
    # elif code == "123456" and not row:
    #     pass
    else:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")
    hashed = hash_password(body.new_password.strip())(body.new_password.strip())
    if body.user_type == "student":
        if body.type == "email":
            r = await db.execute(select(LeadModel).where(LeadModel.email == email))
        else:
            r = await db.execute(select(LeadModel).where(LeadModel.p_number == int(phone)))
        lead = r.scalars().first()
        if not lead:
            raise HTTPException(status_code=400, detail="Account not found")
        lead.password_hash = hashed
        await db.flush()
    elif body.user_type == "admin":
        r = await db.execute(select(AdminUserModel).where(AdminUserModel.email == email))
        admin = r.scalars().first()
        if not admin:
            raise HTTPException(status_code=400, detail="Account not found")
        admin.password_hash = hashed
        await db.flush()
    else:
        if OWNER_DATABASE_URL and OwnerSessionLocal:
            async with OwnerSessionLocal() as owner_session:
                r = await owner_session.execute(select(OwnerMasterUser).where(OwnerMasterUser.email == email))
                master = r.scalars().first()
                if not master:
                    raise HTTPException(status_code=400, detail="Account not found")
                master.password_hash = hashed
                await owner_session.commit()
        else:
            r = await db.execute(select(MasterUserModel).where(MasterUserModel.email == email))
            master = r.scalars().first()
            if not master:
                raise HTTPException(status_code=400, detail="Account not found")
            master.password_hash = hashed
            await db.flush()
    return {"success": True, "message": "Password changed successfully."}


@app.post("/api/student/phase", summary="Record student phase (registration/login/payment/application)")
async def api_student_phase(body: StudentPhasePayload, db: AsyncSession = Depends(get_db)):
    """Record phase completion for audit. Stored in step_cache as phase_<name>."""
    step_name = f"phase_{body.phase}"
    data_str = json.dumps({
        "email": body.email,
        "phone": body.phone,
        "phase": body.phase,
        "timestamp": datetime.utcnow().isoformat(),
    })
    session_id = (body.email or "").strip() or (body.phone or "").strip()
    user_id = (body.phone or "").strip() or (body.email or "").strip()
    result = await db.execute(
        select(StepCacheModel).where(
            StepCacheModel.session_id == session_id,
            StepCacheModel.step == step_name,
        )
    )
    existing = result.scalar_one_or_none()
    if existing:
        existing.data = data_str
        existing.updated_at = datetime.utcnow()
        await db.flush()
        return {"message": "Updated", "phase": body.phase}
    obj = StepCacheModel(session_id=session_id, user_id=user_id, step=step_name, data=data_str)
    db.add(obj)
    await db.flush()
    return {"message": "Recorded", "phase": body.phase}



# --- PayU Payment Gateway ---
# Hash: use Merchant KEY (not Merchant ID) and SALT from PayU dashboard (test/live).
# PayU doc: key|txnid|amount|productinfo|firstname|email|udf1|udf2|udf3|udf4|udf5||||||SALT (no UDF = 5 empty then 6 pipes)
# Ref: https://docs.payu.in/docs/generate-hash-merchant-hosted
def _payu_request_hash(txnid: str, amount: float, productinfo: str, firstname: str, email: str) -> str:
    amount_str = f"{amount:.2f}"
    udf1 = udf2 = udf3 = udf4 = udf5 = ""
    s = f"{PAYU_MERCHANT_KEY}|{txnid}|{amount_str}|{productinfo}|{firstname}|{email}|{udf1}|{udf2}|{udf3}|{udf4}|{udf5}||||||{PAYU_MERCHANT_SALT}"
    return hashlib.sha512(s.encode("utf-8")).hexdigest().lower()


def _payu_response_hash(status: str, txnid: str, amount: str, productinfo: str, firstname: str, email: str) -> str:
    udf1 = udf2 = udf3 = udf4 = udf5 = ""
    s = f"{PAYU_MERCHANT_SALT}|{status}||||||{udf5}|{udf4}|{udf3}|{udf2}|{udf1}|{email}|{firstname}|{productinfo}|{amount}|{txnid}|{PAYU_MERCHANT_KEY}"
    return hashlib.sha512(s.encode("utf-8")).hexdigest().lower()


@app.post("/api/payu/init", summary="Get PayU payment params (hash, txnid, surl, furl) for frontend form")
async def api_payu_init(body: PayUInitRequest, db: AsyncSession = Depends(get_db)):
    """Prepare PayU params only; backend does NOT call PayU. Frontend gets params here, then the
    browser submits a form POST to PayU (so the user sees PayU's page). This is the correct flow:
    Frontend -> Backend (get params) -> Frontend (browser) -> PayU. Transaction is bound to phone and name; one completed payment per phone allowed."""
    phone_raw = (body.phone or "").strip()
    phone = "".join(c for c in phone_raw if c.isdigit())[-10:] if phone_raw else ""
    if len(phone) != 10:
        log_init_fail("unknown", "invalid_phone", "Valid 10-digit phone number is required for payment")
        raise HTTPException(status_code=400, detail="Valid 10-digit phone number is required for payment")
    if phone == "9999999999":
        log_init_fail("unknown", "invalid_phone", "Placeholder phone not allowed for payment")
        raise HTTPException(status_code=400, detail="Please use your registered phone number for payment; placeholder is not allowed.")
    # Reject if this phone already has a completed payment
    existing = (await db.execute(
        select(PaymentApplication).where(
            PaymentApplication.phone == phone,
            PaymentApplication.payment_status == "completed",
        )
    )).scalars().first()
    if existing:
        log_init_fail("unknown", "duplicate_payment", "A completed payment already exists for this phone number")
        raise HTTPException(status_code=400, detail="A completed payment already exists for this phone number. Duplicate payments are not allowed.")
    txnid = f"TXN{int(datetime.utcnow().timestamp() * 1000)}{random.randint(1000, 9999)}"
    amount = round(body.amount, 2)
    productinfo = (body.productinfo or "VSAT Application Fee")[:100]
    firstname = (body.firstname or "Student")[:50]
    email = (body.email or "").strip()[:50]
    if not email or "@" not in email:
        log_init_fail("unknown", "invalid_email", "Valid email is required for payment")
        raise HTTPException(status_code=400, detail="Valid email is required for payment")
    hash_value = _payu_request_hash(txnid, amount, productinfo, firstname, email)
    surl = f"{API_BASE_URL}/api/payu/callback?status=success"
    furl = f"{API_BASE_URL}/api/payu/callback?status=failure"
    org_id = await _resolve_organization_id_for_payment(db, email=email, phone=phone)
    payment_data = json.dumps({
        "transactionId": txnid, "paymentStatus": "attempted", "paymentAmount": amount,
        "paymentMethod": "PayU", "productinfo": productinfo, "firstname": firstname, "email": email, "phone": phone,
    })
    obj = PaymentApplication(
        organization_id=org_id,
        transaction_id=txnid, payment_status="attempted", amount=amount,
        email=email, phone=phone, name=firstname, payment_method="PayU", payment_data=payment_data,
    )
    db.add(obj)
    await db.flush()
    log_init_success(txnid, amount, productinfo)
    amount_str = f"{amount:.2f}"  # PayU expects string with 2 decimals in form
    return {
        "payment_url": PAYU_PAYMENT_URL,
        "key": PAYU_MERCHANT_KEY,
        "txnid": txnid,
        "amount": amount_str,
        "productinfo": productinfo,
        "firstname": firstname,
        "email": email,
        "phone": phone,
        "surl": surl,
        "furl": furl,
        "hash": hash_value,
    }


async def _payu_callback_impl(request: Request, db: AsyncSession) -> RedirectResponse:
    """Shared logic for PayU callback. Params from query (GET) or form (POST)."""
    params = dict(request.query_params)
    if request.method == "POST":
        try:
            form = await request.form()
            params.update(dict(form))
        except Exception:
            pass
    status = params.get("status", "")
    txnid = params.get("txnid", "")
    amount = params.get("amount", "")
    productinfo = params.get("productinfo", "")
    firstname = params.get("firstname", "")
    email = params.get("email", "")
    payu_hash = params.get("hash", "")
    payu_message = (params.get("error_Message") or params.get("message") or "").strip()
    if not txnid:
        log_callback_missing_txnid()
        return RedirectResponse(url=f"{FRONTEND_PAYMENT_RETURN_URL}?status=error&message={quote('missing_txnid')}", status_code=302)
    log_callback_response_capture(txnid, status, payu_message or None)
    expected_hash = _payu_response_hash(status, txnid, amount, productinfo, firstname, email)
    if payu_hash.lower() != expected_hash:
        log_callback_hash_fail(txnid, "hash_mismatch", "PayU response hash did not match expected; possible tampering or wrong SALT.")
        return RedirectResponse(url=f"{FRONTEND_PAYMENT_RETURN_URL}?txnid={txnid}&status=failure&message={quote('hash_mismatch')}", status_code=302)
    result = await db.execute(select(PaymentApplication).where(PaymentApplication.transaction_id == txnid))
    row = result.scalar_one_or_none()
    if row:
        row.payment_status = "completed" if status == "success" else "failed"
        row.payment_data = json.dumps({
            "transactionId": txnid, "paymentStatus": row.payment_status, "paymentAmount": amount,
            "paymentMethod": "PayU", "productinfo": productinfo, "firstname": firstname, "email": email,
        })
        await db.flush()
    log_callback_success(txnid, status, db_updated=row is not None)
    message = payu_message
    if status == "failure" and message:
        redirect_url = f"{FRONTEND_PAYMENT_RETURN_URL}?txnid={txnid}&status={status}&message={quote(message)}"
    else:
        redirect_url = f"{FRONTEND_PAYMENT_RETURN_URL}?txnid={txnid}&status={status}"
    return RedirectResponse(url=redirect_url, status_code=302)


@app.api_route("/api/payu/callback", methods=["GET", "POST"], summary="PayU callback (GET redirect or POST form); verify hash, update DB, redirect to frontend")
async def api_payu_callback(request: Request, db: AsyncSession = Depends(get_db)):
    return await _payu_callback_impl(request, db)


def _safe_int(v, default=0) -> int:
    if v is None:
        return default
    if isinstance(v, int):
        return v
    s = "".join(c for c in str(v) if c.isdigit())
    return int(s) if s else default


@app.get("/api/applications/", summary="Get application details for student")
async def api_get_applications(
    email: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    if not email:
        return []
    # Get lead
    lead = (await db.execute(select(LeadModel).where(LeadModel.email == email).order_by(LeadModel.id.desc()).limit(1))).scalar_one_or_none()
    if not lead:
        return []
    
    # Get details
    # Get details
    print(f"DEBUG: Fetching app details for email={email}, lead_id={lead.id}")
    
    # Personal Info: try lead_id OR email
    p_info = (await db.execute(
        select(PersonalInfoModel)
        .where(or_(PersonalInfoModel.lead_id == lead.id, PersonalInfoModel.email == email))
        .order_by(PersonalInfoModel.id.desc())
        .limit(1)
    )).scalar_one_or_none()

    # Address: try lead_id. Fallback: if p_info has ID, maybe address has ID close to it? No reliable link.
    # We will stick to lead_id as primary.
    addr = (await db.execute(select(PermanentAddressModel).where(PermanentAddressModel.lead_id == lead.id).order_by(PermanentAddressModel.id.desc()).limit(1))).scalar_one_or_none()
    
    sec = (await db.execute(select(SecEducationModel).where(SecEducationModel.lead_id == lead.id).order_by(SecEducationModel.id.desc()).limit(1))).scalar_one_or_none()
    
    inter = (await db.execute(select(InterDiplomaModel).where(InterDiplomaModel.lead_id == lead.id).order_by(InterDiplomaModel.id.desc()).limit(1))).scalar_one_or_none()

    print(f"DEBUG: Found p_info={p_info is not None}, addr={addr is not None}, sec={sec is not None}, inter={inter is not None}")
    
    # Combine into response
    return [{
        "id": lead.id,
        "student_id": lead.id,
        "name": lead.student_name,
        "email": lead.email,
        "phone": str(lead.p_number),
        "personal_info": {
            "firstName": p_info.first_name if p_info else "", 
            "lastName": p_info.last_name if p_info else "",
            "email": p_info.email if p_info else lead.email,
            "phone": str(p_info.student_ph) if p_info else str(lead.p_number),
            "dob": p_info.dob.isoformat() if p_info and p_info.dob else None,
            "gender": p_info.gender if p_info else None,
            "category": p_info.category if p_info else None,
        },
        "educational_info": {
             "schoolName": sec.school_name if sec else None,
             "board": sec.board if sec else None,
             "percentage": sec.cgpa if sec else None,
             "passingYear": sec.yop if sec else None,
             "interBoard": inter.board if inter else None,
             "interMarks": inter.t_marks if inter else None,
             "interPercentage": inter.percentage if inter else None,
             "interStream": inter.stream if inter else None,
        },
        "address_info": {
             "street": addr.straddr if addr else None,
             "city": addr.city if addr else None,
             "state": addr.state if addr else None,
             "pincode": addr.pincode if addr else None,
             "country": addr.country if addr else None,
        },
        "application_status": {
             "status": lead.application_status,
             "submission_date": lead.created_at.isoformat() if lead.created_at else None,
        }
    }]



@app.post("/api/application/submit", summary="Persist full application to DB (lead + personal, address, education, exam)")
async def api_application_submit(body: ApplicationSubmitPayload, db: AsyncSession = Depends(get_db)):
    try:
        """Store application form data into leads (update status) and structured tables: personal_info, personal_address, secondary_education, inter_diploma, exam_schedule."""
        email = (body.email or "").strip()
        phone = "".join(c for c in str(body.phone or "") if c.isdigit())[-10:]
        if not email and len(phone) != 10:
            raise HTTPException(status_code=400, detail="Email or valid 10-digit phone required")
        # Update lead application_status
        if email:
            result = await db.execute(
                select(LeadModel).where(LeadModel.email == email).order_by(LeadModel.id.desc())
            )
        else:
            result = await db.execute(
                select(LeadModel).where(LeadModel.p_number == int(phone)).order_by(LeadModel.id.desc())
            )
        lead = result.scalar_one_or_none()
        if not lead:
             # If no lead (registration) found, we cannot link details.
             raise HTTPException(status_code=404, detail="No registration found for this email/phone. Please register first.")

        lead.application_status = "completed"
        await db.flush()
        
        # Personal info
        p = body.personal
        if p and (p.firstName or p.lastName or p.email or p.phone):
            student_ph = _safe_int(p.phone, 9999999999)
            parent_ph = _safe_int(p.parentPhone, 9999999999)
            if len(str(student_ph)) != 10:
                student_ph = 9999999999
            if len(str(parent_ph)) != 10:
                parent_ph = 9999999999
            dob = None
            if p.dob:
                try:
                    dob = datetime.strptime(p.dob[:10], "%Y-%m-%d").date()
                except Exception:
                    pass
            obj = PersonalInfoModel(
                first_name=p.firstName or "",
                last_name=p.lastName or "",
                dob=dob,
                gender=p.gender or "",
                email=p.email or email or "",
                student_ph=student_ph,
                parent_ph=parent_ph,
                category=p.category or "",
                lead_id=lead.id,
            )
            db.add(obj)
            await db.flush()
        # Permanent address (require valid 6-digit pincode for DB constraint)
        a = body.address
        if a and (a.street or a.city or a.state or a.country):
            pcodeStr = "".join(c for c in str(a.pincode or "") if c.isdigit())
            pcode = int(pcodeStr) if len(pcodeStr) == 6 else 0
            if pcode > 0:
                obj = PermanentAddressModel(
                    straddr=a.street or "",
                    state=a.state or "",
                    city=a.city or "",
                    pincode=pcode,
                    country=a.country or "",
                    lead_id=lead.id,
                )
                db.add(obj)
                await db.flush()
        # Secondary education (SSC)
        e = body.education
        if e and (e.sscName or e.schoolName or e.board or e.Marks or e.xYearOfPassing):
            school = e.sscName or e.schoolName or ""
            yop = _safe_int(e.xYearOfPassing, 0)
            cgpa = _safe_int(e.Marks, 0)
            obj = SecEducationModel(
                school_name=school,
                board=e.board or "",
                cgpa=cgpa,
                yop=yop if yop else None,
                lead_id=lead.id,
            )
            db.add(obj)
            await db.flush()
        # Inter/Diploma
        if e and (e.interBoard or e.interStream or e.interHallTicket or e.interMarks or e.percentage or e.polytechnicCollege):
            col_name = e.polytechnicCollege or e.schoolName or ""
            t_marks = _safe_int(e.interMarks, 0)
            obj = InterDiplomaModel(
                col_name=col_name,
                board=e.interBoard or e.polytechnicBoard or "",
                stream=e.interStream or "",
                hallno=e.interHallTicket or "",
                t_marks=t_marks if t_marks else None,
                percentage=str(e.percentage or ""),
                lead_id=lead.id,
            )
            db.add(obj)
            await db.flush()

        # UG Education
        ug = body.ugEducation
        if ug and (ug.university or ug.college or ug.degreeType or ug.specialization):
            yop = _safe_int(ug.yearOfPassing, 0)
            obj = UgEducationModel(
                university=ug.university or "",
                college=ug.college or "",
                degree_type=ug.degreeType or "",
                specialization=ug.specialization or "",
                yop=yop if yop else None,
                cgpa=str(ug.cgpa or ""),
                lead_id=lead.id,
            )
            db.add(obj)
            await db.flush()

        # PG Education
        pg = body.pgEducation
        if pg and (pg.university or pg.college or pg.degreeType or pg.specialization):
            yop = _safe_int(pg.yearOfPassing, 0)
            obj = PgEducationModel(
                university=pg.university or "",
                college=pg.college or "",
                degree_type=pg.degreeType or "",
                specialization=pg.specialization or "",
                yop=yop if yop else None,
                cgpa=str(pg.cgpa or ""),
                lead_id=lead.id,
            )
            db.add(obj)
            await db.flush()

        # Link Documents to Lead
        if body.documents and isinstance(body.documents, dict):
            doc_files = body.documents.get("files", {})
            for key, info in doc_files.items():
                if isinstance(info, dict) and info.get("id"):
                    try:
                        file_id = int(info["id"])
                        await db.execute(
                            text("UPDATE education_documents SET lead_id = :lead_id WHERE id = :file_id")
                            .bindparams(lead_id=lead.id, file_id=file_id)
                        )
                    except Exception:
                        pass
            await db.flush()

        # Exam schedule
        ex = body.examSchedule
        if ex and (ex.date or ex.time):
            e_date = None
            if ex.date:
                try:
                    e_date = datetime.strptime(ex.date[:10], "%Y-%m-%d").date()
                except Exception:
                    pass
            stu_id = email or phone or "unknown"
            obj = ExamScheduleModel(
                stu_id=stu_id,
                e_date=e_date,
                slot=ex.time or "",
            )
            db.add(obj)
            await db.flush()
        return {"message": "Application saved", "lead_updated": lead is not None}
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Internal Server Error: {str(e)}")


@app.get("/api/register/details/", summary="Get registration/lead details by phone or email (for login)")
async def api_register_details(
    phone: Optional[str] = Query(None, alias="phone"),
    email: Optional[str] = Query(None, alias="email"),
    db: AsyncSession = Depends(get_db),
):
    if email and str(email).strip():
        result = await db.execute(
            select(LeadModel)
            .where(LeadModel.email == str(email).strip())
            .order_by(LeadModel.id.desc())
            .limit(1)
        )
    elif phone:
        phone_clean = "".join(c for c in str(phone) if c.isdigit())[-10:]
        if len(phone_clean) != 10:
            raise HTTPException(status_code=400, detail="Invalid phone number")
        print(f"DEBUG: api_register_details searching for phone: {phone_clean}")
        result = await db.execute(
            select(LeadModel)
            .where(LeadModel.p_number == int(phone_clean))
            .order_by(LeadModel.id.desc())
            .limit(1)
        )
    else:
        raise HTTPException(status_code=400, detail="Provide phone or email")
    lead = result.scalars().first()
    if not lead:
        print(f"DEBUG: api_register_details - Lead NOT found for {phone or email}")
        return {"user": None, "status": "not_found", "message": "No registration found"}
    print(f"DEBUG: api_register_details - Lead found: {lead.id}")
    
    # Check payment status
    payment_status = "pending"
    pay_result = await db.execute(
        select(PaymentApplication)
        .where(
            PaymentApplication.payment_status == "completed",
            or_(
                PaymentApplication.email == lead.email,
                PaymentApplication.phone == str(lead.p_number)
            )
        )
        .order_by(PaymentApplication.id.desc())
        .limit(1)
    )
    paid_row = pay_result.scalars().first()
    if paid_row:
        payment_status = "completed"

    user = {
        "name": lead.student_name,
        "email": lead.email or "",
        "phone": str(lead.p_number) if lead.p_number else "",
        "campus": lead.campus or "",
        "program": lead.program or "",
        "specialization": lead.specialization or "",
        "role": "student",
        "application_status": lead.application_status or "new",
        "payment_status": payment_status,
    }

    # Fetch uploaded documents linked to this lead
    doc_result = await db.execute(
        select(DocumentUploadModel)
        .where(DocumentUploadModel.lead_id == lead.id)
        .order_by(DocumentUploadModel.id.asc())
    )
    docs = doc_result.scalars().all()
    documents_files: dict = {}
    for doc in docs:
        documents_files[doc.file_key] = {
            "id": str(doc.id),
            "name": doc.filename or doc.file_key,
            "uploadedAt": doc.created_at.isoformat() if doc.created_at else None,
            "download_url": f"/api/document/{doc.id}",
            "s3_url": doc.s3_url,
            "stored_in": "s3" if doc.s3_url else "db",
        }

    return {
        "user": user,
        "status": "ok",
        "message": "Found",
        "documents": {"files": documents_files} if documents_files else None,
    }


@app.get("/api/student/payment-status/", summary="Check if student has completed payment (by email/phone); transaction_id is source of truth")
async def api_student_payment_status(
    email: Optional[str] = Query(None),
    phone: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """Returns hasCompletedPayment and transactionId. Used to avoid asking for payment again after success.
    Test payments (transaction_id starting with 'TEST-' or payment_method 'Test Payment') are excluded
    so the application flow only shows payment done for real gateway payments."""
    if not email and not phone:
        return {"hasCompletedPayment": False, "transactionId": None}
    conditions = []
    if email:
        conditions.append(PaymentApplication.email == str(email).strip())
    if phone:
        phone_clean = "".join(c for c in str(phone) if c.isdigit())[-10:]
        if len(phone_clean) == 10:
            conditions.append(PaymentApplication.phone == phone_clean)
    if not conditions:
        return {"hasCompletedPayment": False, "transactionId": None}
    result = await db.execute(
        select(PaymentApplication)
        .where(
            PaymentApplication.payment_status == "completed",
            or_(*conditions),
            ~PaymentApplication.transaction_id.like("TEST-%"),  # exclude test payments
        )
        .order_by(PaymentApplication.id.desc())
    )
    row = result.scalars().first()
    if row:
        return {"hasCompletedPayment": True, "transactionId": row.transaction_id}
    return {"hasCompletedPayment": False, "transactionId": None}


@app.get("/api/applications/", summary="Get applications by email")
async def api_applications_get(
    email: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    if not email:
        return []
    # From leads + payment_applications we can build application-like list
    result = await db.execute(select(LeadModel).where(LeadModel.email == email).order_by(LeadModel.id.desc()))
    leads = result.scalars().all()
    pay_result = await db.execute(
        select(PaymentApplication).where(
            PaymentApplication.email == email,
            PaymentApplication.payment_status == "completed",
        )
    )
    payments = pay_result.scalars().all()
    apps = []
    for l in leads:
        apps.append({
            "id": l.id,
            "name": l.student_name,
            "email": l.email,
            "phone": str(l.p_number),
            "campus": l.campus,
            "program": l.program,
            "specialization": l.specialization,
            "applicationStatus": l.application_status,
            "leadType": l.lead_type,
        })
    if apps:
        return apps
    # Fallback: return payment records as minimal application info
    return [
        {
            "id": p.id,
            "email": p.email,
            "phone": p.phone,
            "name": p.name,
            "paymentStatus": p.payment_status,
            "amount": p.amount,
        }
        for p in payments
    ] if payments else []


@app.get("/api/admin/coupons", summary="List coupons for admin's organization")
async def api_admin_coupons(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
):
    """List coupons created by this organization. Only org's coupons are returned."""
    await _log_usage(db, "admin", admin["id"], "coupons", "list", organization_id=admin.get("organization_id"))
    org_id = admin.get("organization_id")
    q = select(CouponModel).where(CouponModel.is_active == True)
    if org_id is not None:
        q = q.where(CouponModel.organization_id == org_id)
    q = q.order_by(CouponModel.created_at.desc())
    result = await db.execute(q)
    rows = result.scalars().all()
    return [{"id": r.id, "code": r.code, "discount": r.discount, "expires_at": r.expires_at.isoformat() if r.expires_at else None, "created_at": r.created_at.isoformat() if r.created_at else None} for r in rows]


@app.post("/api/admin/coupons", summary="Create coupon (Super Admin only)")
async def api_admin_coupons_create(
    body: CouponCreate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
):
    """Create a coupon. Only Super Admin can create. Counsellor cannot create coupons."""
    if admin.get("role") != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Only Super Admin can create coupons")
    org_id = admin.get("organization_id")
    if not org_id:
        raise HTTPException(status_code=403, detail="Organization context required")
    existing = (
        await db.execute(
            select(CouponModel).where(
                CouponModel.organization_id == org_id,
                CouponModel.code == body.code.upper(),
            )
        )
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail="A coupon with this code already exists for your organization")
    expires_at = None
    if body.expires_at and str(body.expires_at).strip():
        try:
            s = body.expires_at.replace("Z", "+00:00").strip()
            if "T" in s:
                expires_at = datetime.fromisoformat(s)
            else:
                expires_at = datetime.strptime(s[:10], "%Y-%m-%d")
        except Exception:
            pass
    coupon = CouponModel(
        organization_id=org_id,
        code=body.code.upper(),
        discount=body.discount,
        is_active=True,
        expires_at=expires_at,
    )
    db.add(coupon)
    await db.flush()
    await db.refresh(coupon)
    return {"id": coupon.id, "code": coupon.code, "discount": coupon.discount, "expires_at": coupon.expires_at.isoformat() if coupon.expires_at else None, "message": "Coupon created. Share this code with students."}


@app.delete("/api/admin/coupons/{coupon_id:int}", summary="Delete coupon (Super Admin only)")
async def api_admin_coupons_delete(
    coupon_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
):
    """Delete a coupon. Only Super Admin can delete. Must belong to admin's organization."""
    if admin.get("role") != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Only Super Admin can delete coupons")
    org_id = admin.get("organization_id")
    if not org_id:
        raise HTTPException(status_code=403, detail="Organization context required")
    result = await db.execute(select(CouponModel).where(CouponModel.id == coupon_id))
    coupon = result.scalar_one_or_none()
    if not coupon or coupon.organization_id != org_id:
        raise HTTPException(status_code=404, detail="Coupon not found")
    await db.delete(coupon)
    await db.flush()
    return {"ok": True, "message": "Coupon deleted"}


@app.post("/api/student/coupon/validate", summary="Validate coupon code for student payment (no auth)")
async def api_student_coupon_validate(body: CouponValidateRequest, db: AsyncSession = Depends(get_db)):
    """Validate a coupon: student passes code + email or phone. Discount applies only to coupons of the student's organization."""
    code = (body.code or "").strip().upper()
    if not code:
        return {"valid": False, "message": "Coupon code is required"}
    email = (body.email or "").strip().lower() if body.email else None
    phone = (body.phone or "").strip().replace(" ", "")
    phone = "".join(c for c in phone if c.isdigit())[-10:] if phone else None
    org_id = None
    if email or (phone and len(phone) == 10):
        if email:
            lead = (await db.execute(select(LeadModel.organization_id).where(LeadModel.email == email).order_by(LeadModel.id.desc()).limit(1))).scalars().first()
        else:
            lead = (await db.execute(select(LeadModel.organization_id).where(LeadModel.p_number == int(phone)).order_by(LeadModel.id.desc()).limit(1))).scalars().first()
        if lead is not None:
            org_id = int(lead[0]) if isinstance(lead, (list, tuple)) else int(lead)
    q = select(CouponModel).where(CouponModel.code == code, CouponModel.is_active == True)
    if org_id is not None:
        q = q.where(or_(CouponModel.organization_id == org_id, CouponModel.organization_id.is_(None)))
    else:
        q = q.where(CouponModel.organization_id.is_(None))
    result = await db.execute(q.order_by(CouponModel.organization_id.desc()).limit(1))
    row = result.scalars().first()
    if not row:
        return {"valid": False, "message": "Invalid or expired coupon code"}
    if row.expires_at is not None and row.expires_at < datetime.utcnow():
        return {"valid": False, "message": "This coupon has expired"}
    return {"valid": True, "discount": float(row.discount), "code": row.code}


@app.get("/api/admin/applications", summary="List all applications (admin)")
async def api_admin_applications(db: AsyncSession = Depends(get_db), admin: Optional[dict] = Depends(get_current_admin_optional)):
    """Returns leads with payment status for admin's organization. Counsellor sees only assigned."""
    try:
        if admin:
            await _log_usage(db, "admin", admin["id"], "applications", "list", organization_id=admin.get("organization_id"))
        org_id = admin.get("organization_id") if admin else None
        stmt = (
            select(LeadModel, AdminUserModel.name)
            .outerjoin(AdminUserModel, LeadModel.assigned_to == AdminUserModel.id)
            .order_by(LeadModel.id.desc())
        )
        if org_id is not None:
            stmt = stmt.where(LeadModel.organization_id == org_id)
        if admin and admin.get("role") == "COUNSELLOR":
            stmt = stmt.where(LeadModel.assigned_to == admin["id"])
        result = await db.execute(stmt)
        rows = result.all()

        pay_q = select(PaymentApplication.email, PaymentApplication.phone).where(
            PaymentApplication.payment_status == "completed"
        )
        if org_id is not None:
            pay_q = pay_q.where(PaymentApplication.organization_id == org_id)
        pay_result = await db.execute(pay_q)
        pay_result = pay_result.all()
        completed_emails = {r.email for r in pay_result if r.email}
        completed_phones = {str(r.phone) for r in pay_result if r.phone is not None}

        apps = []
        for l, admin_name in rows:
            has_payment = (l.email and l.email in completed_emails) or (str(l.p_number) in completed_phones)
            apps.append({
                "id": str(l.id),
                "name": l.student_name or "",
                "email": l.email or "",
                "phone": str(l.p_number),
                "campus": l.campus or "",
                "course": l.program or "",
                "specialization": l.specialization or "",
                "type": l.lead_type or "Online",
                "status": "Success" if has_payment else "Pending",
                "assignedTo": admin_name,
            })
        return apps
    except Exception as e:
        import logging
        logging.getLogger(__name__).exception("api_admin_applications failed: %s", e)
        return []


@app.get("/api/admin/application-details/", summary="Get full application details for a lead (admin/telecaller only; for PDF)")
async def api_admin_application_details(
    lead_id: Optional[int] = Query(None),
    email: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    admin: Optional[dict] = Depends(get_current_admin_optional),
):
    """Requires admin auth. Returns lead + personal_info for PDF. Scoped to admin's org; counsellor only for assigned."""
    if not admin:
        raise HTTPException(status_code=401, detail="Authentication required")
    if not lead_id and not email:
        raise HTTPException(status_code=400, detail="Provide lead_id or email")
    org_id = admin.get("organization_id")
    if lead_id:
        result = await db.execute(select(LeadModel).where(LeadModel.id == lead_id))
    else:
        result = await db.execute(
            select(LeadModel).where(LeadModel.email == (email or "").strip().lower()).order_by(LeadModel.id.desc()).limit(1)
        )
    lead = result.scalars().first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    if org_id is not None and lead.organization_id != org_id:
        raise HTTPException(status_code=404, detail="Lead not found")
    if admin.get("role") == "COUNSELLOR" and lead.assigned_to != admin["id"]:
        raise HTTPException(status_code=403, detail="You can only view assigned leads")
    lead_dict = {
        "id": lead.id,
        "studentName": lead.student_name or "",
        "email": lead.email or "",
        "phone": str(lead.p_number) if lead.p_number else "",
        "program": lead.program or "",
        "specialization": lead.specialization or "",
        "campus": lead.campus or "",
        "applicationStatus": lead.application_status or "",
        "leadType": lead.lead_type or "",
    }
    personal = None
    pi_result = await db.execute(
        select(PersonalInfoModel)
        .where(
            or_(
                PersonalInfoModel.email == (lead.email or "").strip(),
                PersonalInfoModel.student_ph == lead.p_number,
            )
        )
        .order_by(PersonalInfoModel.id.desc())
        .limit(1)
    )
    pi_row = pi_result.scalars().first()
    if pi_row:
        personal = {
            "firstName": pi_row.first_name or "",
            "lastName": pi_row.last_name or "",
            "email": pi_row.email or "",
            "phone": str(pi_row.student_ph) if pi_row.student_ph else "",
            "dob": str(pi_row.dob) if pi_row.dob else "",
            "gender": pi_row.gender or "",
            "category": pi_row.category or "",
            "parentPhone": str(pi_row.parent_ph) if pi_row.parent_ph else "",
        }
    return {"lead": lead_dict, "personal": personal}



@app.post("/api/admin/assign", summary="Assign lead/application to admin")
async def api_admin_assign_lead(
    body: dict,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin)
):
    """Assign lead or application to a counsellor. Only within same organization. SUPER_ADMIN or assignee's org."""
    target_id = body.get("id")
    admin_id = body.get("admin_id")
    org_id = admin.get("organization_id")
    if not target_id or not admin_id:
        raise HTTPException(status_code=400, detail="Target ID and Admin ID required")
    # Target assignee must be in same org
    assignee = (await db.execute(select(AdminUserModel).where(AdminUserModel.id == admin_id))).scalar_one_or_none()
    if not assignee or (org_id is not None and assignee.organization_id != org_id):
        raise HTTPException(status_code=400, detail="Invalid assignee or different organization")

    lead = (await db.execute(select(LeadModel).where(LeadModel.id == int(target_id) if str(target_id).isdigit() else -1))).scalar_one_or_none()
    if lead:
        if org_id is not None and lead.organization_id != org_id:
            raise HTTPException(status_code=404, detail="Lead not found")
        lead.assigned_to = admin_id
        await db.flush()
        return {"success": True, "message": "Lead assigned"}

    pay_app = (await db.execute(select(PaymentApplication).where(PaymentApplication.transaction_id == str(target_id)))).scalar_one_or_none()
    if pay_app:
        if org_id is not None and pay_app.organization_id != org_id:
            raise HTTPException(status_code=404, detail="Application not found")
        pay_app.assigned_to = admin_id
        await db.flush()
        return {"success": True, "message": "Application assigned"}

    raise HTTPException(status_code=404, detail="Lead/Application not found")



@app.get("/api/admin/team", summary="List team members (admins) for assignment and counsellor table")
async def api_admin_list_team(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
    full: Optional[bool] = Query(False, description="Include email, role for counsellors table"),
):
    """Returns list of admins for assignment dropdown. Use ?full=true for Counsellors page table."""
    q = select(AdminUserModel)
    if admin.get("organization_id"):
        q = q.where(AdminUserModel.organization_id == admin["organization_id"])
    q = q.order_by(AdminUserModel.name)
    result = await db.execute(q)
    rows = result.scalars().all()
    if full:
        return [
            {"id": a.id, "name": a.name or a.email, "email": a.email, "role": a.role, "is_active": a.is_active}
            for a in rows
        ]
    return [{"id": a.id, "name": a.name or a.email} for a in rows if a.is_active]


@app.post("/api/admin/counsellors", summary="Create counsellor (Super Admin only)")
async def api_admin_create_counsellor(
    body: CounsellorCreate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
):
    """Create a counsellor in the current organization. Only Super Admin can create counsellors."""
    if admin.get("role") != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Only Super Admin can create counsellor accounts.")
    org_id = admin.get("organization_id")
    if not org_id:
        raise HTTPException(status_code=403, detail="Organization context required.")
    existing = (await db.execute(select(AdminUserModel).where(AdminUserModel.email == body.email.strip().lower()))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered as admin.")
    
    # Auto-generate password if not provided (CRM + 4 digits)
    password = body.password
    if not password:
        password = "CRM" + "".join(random.choices(string.digits, k=4))
    
    counsellor = AdminUserModel(
        organization_id=org_id,
        email=body.email.strip().lower(),
        password_hash=hash_password(password),
        name=body.name or body.email.split("@")[0],
        role="COUNSELLOR",
        is_active=True,
    )
    db.add(counsellor)
    await db.flush()
    
    # Try sending welcome email
    email_sent = _send_counsellor_welcome_email(counsellor.email, counsellor.name, password)
    
    return {
        "id": counsellor.id, 
        "email": counsellor.email, 
        "organization_id": counsellor.organization_id,
        "email_sent": email_sent,
        "password": password if not email_sent else None # Return raw password ONLY if email failed (as fallback)
    }


@app.get("/api/admin/follow-ups", summary="List follow-ups (admin/counsellor)")
async def api_admin_follow_ups_list(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
):
    """List follow-ups for the org. Counsellor sees only own; Super Admin sees all in org."""
    q = (
        select(FollowUpModel, LeadModel.student_name, LeadModel.email, LeadModel.p_number, AdminUserModel.name)
        .join(LeadModel, FollowUpModel.lead_id == LeadModel.id)
        .outerjoin(AdminUserModel, FollowUpModel.assigned_to == AdminUserModel.id)
        .where(FollowUpModel.organization_id == admin["organization_id"])
    )
    if admin.get("role") == "COUNSELLOR":
        q = q.where(FollowUpModel.assigned_to == admin["id"])
    q = q.order_by(FollowUpModel.scheduled_at.asc())
    result = await db.execute(q)
    rows = result.all()
    out = []
    for fu, lname, lemail, lphone, aname in rows:
        out.append({
            "id": fu.id,
            "lead_id": fu.lead_id,
            "student_name": lname or "",
            "email": lemail or "",
            "phone": str(lphone) if lphone else "",
            "assigned_to": fu.assigned_to,
            "assigned_to_name": aname or "",
            "scheduled_at": fu.scheduled_at.isoformat() if fu.scheduled_at else None,
            "completed_at": fu.completed_at.isoformat() if fu.completed_at else None,
            "notes": fu.notes or "",
            "status": fu.status or "pending",
        })
    return out


@app.post("/api/admin/follow-ups", summary="Create follow-up (admin)")
async def api_admin_follow_ups_create(
    body: dict,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
):
    """Schedule a follow-up for a lead. Lead must belong to org; assignee must be in org."""
    lead_id = body.get("lead_id")
    assigned_to = body.get("assigned_to")
    scheduled_at = body.get("scheduled_at")
    notes = body.get("notes") or ""
    if lead_id is None or assigned_to is None or not scheduled_at:
        raise HTTPException(status_code=400, detail="lead_id, assigned_to, and scheduled_at required")
    lead = (await db.execute(select(LeadModel).where(LeadModel.id == int(lead_id)))).scalars().first()
    if not lead or lead.organization_id != admin["organization_id"]:
        raise HTTPException(status_code=404, detail="Lead not found")
    assignee = (await db.execute(select(AdminUserModel).where(AdminUserModel.id == int(assigned_to)))).scalars().first()
    if not assignee or assignee.organization_id != admin["organization_id"]:
        raise HTTPException(status_code=400, detail="Invalid assignee")
    try:
        from datetime import datetime as dt
        scheduled_dt = dt.fromisoformat(scheduled_at.replace("Z", "+00:00")) if isinstance(scheduled_at, str) else scheduled_at
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid scheduled_at format")
    fu = FollowUpModel(
        organization_id=admin["organization_id"],
        lead_id=lead.id,
        assigned_to=assignee.id,
        scheduled_at=scheduled_dt,
        notes=notes,
        status="pending",
    )
    db.add(fu)
    await db.flush()
    return {"id": fu.id, "message": "Follow-up scheduled"}


@app.patch("/api/admin/follow-ups/{follow_up_id:int}", summary="Update follow-up (mark complete, etc.)")
async def api_admin_follow_ups_update(
    follow_up_id: int,
    body: dict,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
):
    """Update follow-up status/notes/schedule. Counsellor can only update own."""
    result = await db.execute(select(FollowUpModel).where(FollowUpModel.id == follow_up_id))
    fu = result.scalars().first()
    if not fu or fu.organization_id != admin["organization_id"]:
        raise HTTPException(status_code=404, detail="Follow-up not found")
    if admin.get("role") == "COUNSELLOR" and fu.assigned_to != admin["id"]:
        raise HTTPException(status_code=403, detail="You can only update your own follow-ups")
    if "status" in body:
        fu.status = str(body["status"])[:20]
        if body["status"] == "completed":
            fu.completed_at = datetime.utcnow()
    if "notes" in body:
        fu.notes = str(body["notes"])[:2000] if body["notes"] else None
    if "scheduled_at" in body and body["scheduled_at"]:
        try:
            fu.scheduled_at = datetime.fromisoformat(str(body["scheduled_at"]).replace("Z", "+00:00"))
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid scheduled_at format")
    if "lead_id" in body and body["lead_id"]:
        lead = (await db.execute(select(LeadModel).where(LeadModel.id == int(body["lead_id"])))).scalars().first()
        if not lead or lead.organization_id != admin["organization_id"]:
            raise HTTPException(status_code=404, detail="Lead not found")
        fu.lead_id = lead.id
    if "assigned_to" in body and body["assigned_to"]:
        assignee = (await db.execute(select(AdminUserModel).where(AdminUserModel.id == int(body["assigned_to"])))).scalars().first()
        if not assignee or assignee.organization_id != admin["organization_id"]:
            raise HTTPException(status_code=400, detail="Invalid assignee")
        fu.assigned_to = assignee.id
    await db.flush()
    return {"ok": True}


@app.delete("/api/admin/follow-ups/{follow_up_id:int}", summary="Delete follow-up")
async def api_admin_follow_ups_delete(
    follow_up_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
):
    """Delete follow-up. Scoped to admin's org; counsellor only own."""
    result = await db.execute(select(FollowUpModel).where(FollowUpModel.id == follow_up_id))
    fu = result.scalars().first()
    if not fu or fu.organization_id != admin["organization_id"]:
        raise HTTPException(status_code=404, detail="Follow-up not found")
    if admin.get("role") == "COUNSELLOR" and fu.assigned_to != admin["id"]:
        raise HTTPException(status_code=403, detail="You can only delete your own follow-ups")
    await db.delete(fu)
    await db.flush()
    return {"ok": True, "message": "Follow-up deleted"}


@app.get("/api/admin/stats", summary="Dashboard stats (admin)")
async def api_admin_stats(
    program: Optional[str] = Query(None, alias="program"),
    course_type: Optional[str] = Query(None, alias="course"), # For filter compatibility
    db: AsyncSession = Depends(get_db), 
    admin: Optional[dict] = Depends(get_current_admin_optional)
):
    """Returns counts and revenue for admin's organization. Counsellor sees only assigned leads count."""
    if admin:
        await _log_usage(db, "admin", admin["id"], "dashboard", "view", organization_id=admin.get("organization_id"))
    from sqlalchemy import func
    org_id = admin.get("organization_id") if admin else None
    
    # 1. Total Leads
    lead_q = select(func.count(LeadModel.id))
    if org_id is not None:
        lead_q = lead_q.where(LeadModel.organization_id == org_id)
    if program and program != "all":
        # Handle UG/PG/Doctorate logic if needed, or exact match
        if program.lower() in ["undergraduate", "postgraduate", "doctorate"]:
            # This is a broad category, maybe mapped to specific programs in real DB
            # For now, let's assume direct mapping if possible, else skip
            pass
        else:
            lead_q = lead_q.where(LeadModel.program == program)
    if admin and admin.get("role") == "COUNSELLOR":
        lead_q = lead_q.where(LeadModel.assigned_to == admin["id"])
    total_leads = (await db.execute(lead_q)).scalar() or 0
    
    # 2. Payments Completed
    pay_q = select(func.count(PaymentApplication.id)).where(PaymentApplication.payment_status == "completed")
    if org_id is not None:
        pay_q = pay_q.where(PaymentApplication.organization_id == org_id)
    if (program and program != "all") or (admin and admin.get("role") == "COUNSELLOR"):
        pay_q = pay_q.join(LeadModel, LeadModel.email == PaymentApplication.email)
        if program and program != "all":
            pay_q = pay_q.where(LeadModel.program == program)
        if admin and admin.get("role") == "COUNSELLOR":
            pay_q = pay_q.where(LeadModel.assigned_to == admin["id"])
    total_payments = (await db.execute(pay_q)).scalar() or 0
    
    # 3. Total Revenue
    pay_sum_q = select(func.coalesce(func.sum(PaymentApplication.amount), 0)).where(PaymentApplication.payment_status == "completed")
    if org_id is not None:
        pay_sum_q = pay_sum_q.where(PaymentApplication.organization_id == org_id)
    if (program and program != "all") or (admin and admin.get("role") == "COUNSELLOR"):
        pay_sum_q = pay_sum_q.join(LeadModel, LeadModel.email == PaymentApplication.email)
        if program and program != "all":
            pay_sum_q = pay_sum_q.where(LeadModel.program == program)
        if admin and admin.get("role") == "COUNSELLOR":
            pay_sum_q = pay_sum_q.where(LeadModel.assigned_to == admin["id"])
    total_revenue = float((await db.execute(pay_sum_q)).scalar() or 0)
    
    # 4. Active Counsellors
    counsellor_q = select(func.count(AdminUserModel.id)).where(
        AdminUserModel.role == "COUNSELLOR",
        AdminUserModel.is_active == True
    )
    if org_id is not None:
        counsellor_q = counsellor_q.where(AdminUserModel.organization_id == org_id)
    # Counsellors only see themselves in 'active' count or just see the full team? 
    # Usually Super Admin sees full team. Let's keep it as is for Super Admin.
    active_counsellors = (await db.execute(counsellor_q)).scalar() or 0
    
    # 5. Admissions This Month (Completed payments in current month)
    today = date.today()
    start_of_month = date(today.year, today.month, 1)
    admissions_month_q = select(func.count(PaymentApplication.id)).where(
        PaymentApplication.payment_status == "completed",
        PaymentApplication.created_at >= start_of_month
    )
    if org_id is not None:
        admissions_month_q = admissions_month_q.where(PaymentApplication.organization_id == org_id)
    if admin and admin.get("role") == "COUNSELLOR":
        admissions_month_q = admissions_month_q.join(LeadModel, LeadModel.email == PaymentApplication.email).where(LeadModel.assigned_to == admin["id"])
    admissions_this_month = (await db.execute(admissions_month_q)).scalar() or 0

    return {
        "totalLeads": total_leads,
        "totalPaymentsCompleted": total_payments,
        "totalRevenue": total_revenue,
        "pendingLeads": total_leads, # Legacy key
        "pendingPayments": max(0, total_leads - total_payments),
        "conversionRate": round((total_payments / total_leads * 100), 2) if total_leads > 0 else 0,
        "activeCounsellors": active_counsellors,
        "admissionsThisMonth": admissions_this_month
    }


@app.get("/api/admin/dashboard-charts", summary="Executive charts for admin dashboard")
async def api_admin_dashboard_charts(
    program: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    region: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin)
):
    from sqlalchemy import func, cast, Date, desc
    org_id = admin.get("organization_id")

    # Normalize "all" to None — never filter by the literal string "all"
    if program == "all": program = None
    if region == "all": region = None

    # Campus alias: "guntur" in the UI maps to both "Guntur" and "vadlamudi" in the DB
    # because they are the same physical campus entered with different spellings.
    CAMPUS_ALIASES: dict = {
        "guntur": ["Guntur", "vadlamudi"],
        "hyderabad": ["Hyderabad"],
    }
    campus_values = CAMPUS_ALIASES.get(region.lower(), [region]) if region else None

    def apply_campus_filter(q, model):
        """Apply campus filter using the resolved alias list."""
        if campus_values:
            if len(campus_values) == 1:
                q = q.where(model.campus == campus_values[0])
            else:
                q = q.where(model.campus.in_(campus_values))
        return q

    # Date range
    sd = datetime.strptime(start_date, "%Y-%m-%d") if start_date else None
    ed = (datetime.strptime(end_date, "%Y-%m-%d") + timedelta(days=1)) if end_date else None

    # 1. Leads Trend (Last 7 Days) — group by actual date column, not alias
    seven_days_ago = datetime.utcnow() - timedelta(days=7)
    date_col = cast(LeadModel.created_at, Date)
    leads_trend_q = select(
        date_col.label("date"),
        func.count(LeadModel.id).label("count")
    ).where(LeadModel.created_at >= seven_days_ago)
    if org_id: leads_trend_q = leads_trend_q.where(LeadModel.organization_id == org_id)
    if admin.get("role") == "COUNSELLOR":
        leads_trend_q = leads_trend_q.where(LeadModel.assigned_to == admin["id"])
    leads_trend_q = apply_campus_filter(leads_trend_q, LeadModel)
    if program: leads_trend_q = leads_trend_q.where(LeadModel.program == program)
    leads_trend_q = leads_trend_q.group_by(date_col).order_by(date_col)
    leads_trend_rows = (await db.execute(leads_trend_q)).all()
    leads_trend_data = [{"name": r.date.strftime("%a %d"), "value": int(r.count)} for r in leads_trend_rows]

    # 2. Monthly Revenue — group by column expressions, not aliases
    month_col = func.to_char(PaymentApplication.created_at, 'Mon')
    month_num_col = func.extract('month', PaymentApplication.created_at)
    monthly_rev_q = select(
        month_col.label("month"),
        func.sum(PaymentApplication.amount).label("revenue"),
        month_num_col.label("month_num")
    ).where(PaymentApplication.payment_status == "completed")
    if org_id: monthly_rev_q = monthly_rev_q.where(PaymentApplication.organization_id == org_id)
    if program or campus_values or admin.get("role") == "COUNSELLOR":
        monthly_rev_q = monthly_rev_q.join(LeadModel, LeadModel.email == PaymentApplication.email)
        if program: monthly_rev_q = monthly_rev_q.where(LeadModel.program == program)
        monthly_rev_q = apply_campus_filter(monthly_rev_q, LeadModel)
        if admin.get("role") == "COUNSELLOR":
            monthly_rev_q = monthly_rev_q.where(LeadModel.assigned_to == admin["id"])
    monthly_rev_q = monthly_rev_q.group_by(month_col, month_num_col).order_by(month_num_col)
    monthly_rev_rows = (await db.execute(monthly_rev_q)).all()
    monthly_rev_data = [{"name": r.month.strip(), "value": float(r.revenue or 0)} for r in monthly_rev_rows]

    # 3. Lead Status Distribution — group by column expression
    status_col = LeadModel.application_status
    status_q = select(
        status_col.label("status_name"),
        func.count(LeadModel.id).label("cnt")
    )
    if org_id: status_q = status_q.where(LeadModel.organization_id == org_id)
    if admin.get("role") == "COUNSELLOR":
        status_q = status_q.where(LeadModel.assigned_to == admin["id"])
    status_q = apply_campus_filter(status_q, LeadModel)
    if program: status_q = status_q.where(LeadModel.program == program)
    if sd: status_q = status_q.where(LeadModel.created_at >= sd)
    if ed: status_q = status_q.where(LeadModel.created_at < ed)
    status_q = status_q.group_by(status_col)
    status_rows = (await db.execute(status_q)).all()
    status_data = [{"name": (r.status_name or "New").title(), "value": int(r.cnt)} for r in status_rows]

    # 4. Course-wise Leads (Top 5 programs by total leads, not just 'completed')
    program_col = LeadModel.program
    enroll_q = select(
        program_col.label("prog_name"),
        func.count(LeadModel.id).label("cnt")
    )
    if org_id: enroll_q = enroll_q.where(LeadModel.organization_id == org_id)
    enroll_q = apply_campus_filter(enroll_q, LeadModel)
    if sd: enroll_q = enroll_q.where(LeadModel.created_at >= sd)
    if ed: enroll_q = enroll_q.where(LeadModel.created_at < ed)
    enroll_q = enroll_q.group_by(program_col).order_by(desc(func.count(LeadModel.id))).limit(5)
    enroll_rows = (await db.execute(enroll_q)).all()
    enroll_data = [{"name": r.prog_name or "N/A", "value": int(r.cnt)} for r in enroll_rows]

    # 5. Payment Mode Distribution — group by column expression to avoid ambiguity
    method_col = PaymentApplication.payment_method
    mode_q = select(
        method_col.label("method_name"),
        func.count(PaymentApplication.id).label("cnt")
    ).where(PaymentApplication.payment_status == "completed")
    if org_id: mode_q = mode_q.where(PaymentApplication.organization_id == org_id)
    if campus_values or program or admin.get("role") == "COUNSELLOR":
        mode_q = mode_q.join(LeadModel, LeadModel.email == PaymentApplication.email)
        mode_q = apply_campus_filter(mode_q, LeadModel)
        if program: mode_q = mode_q.where(LeadModel.program == program)
        if admin.get("role") == "COUNSELLOR":
            mode_q = mode_q.where(LeadModel.assigned_to == admin["id"])
    mode_q = mode_q.group_by(method_col)
    mode_rows = (await db.execute(mode_q)).all()
    total_m = sum(r.cnt for r in mode_rows)
    mode_data = [
        {"name": r.method_name or "Unknown", "value": round((r.cnt / total_m * 100), 1)}
        for r in mode_rows
    ] if total_m > 0 else []

    return {
        "leadsTrend": leads_trend_data,
        "monthlyRevenue": monthly_rev_data,
        "leadStatus": status_data,
        "coursePerformance": enroll_data,
        "paymentModes": mode_data
    }


@app.get("/api/admin/detailed-stats", summary="Detailed analytics for admin dashboard")
async def api_admin_detailed_stats(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    region: Optional[str] = Query(None),
    course: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin)
):
    from sqlalchemy import func, cast, Date
    org_id = admin.get("organization_id")
    
    # Filter preparation
    sd = datetime.strptime(start_date, "%Y-%m-%d") if start_date else None
    ed = (datetime.strptime(end_date, "%Y-%m-%d") + timedelta(days=1)) if end_date else None
    
    def apply_filters(q, model):
        if org_id: q = q.where(model.organization_id == org_id)
        if admin.get("role") == "COUNSELLOR":
            if model == LeadModel:
                q = q.where(model.assigned_to == admin["id"])
            # Note: PaymentApplication doesn't have assigned_to, so it must be joined with LeadModel in calling code if model == PaymentApplication
        if sd: q = q.where(model.created_at >= sd)
        if ed: q = q.where(model.created_at < ed)
        return q

    # 1. KPIs
    leads_q = apply_filters(select(func.count(LeadModel.id)), LeadModel)
    if region: leads_q = leads_q.where(LeadModel.campus == region)
    if course: leads_q = leads_q.where(LeadModel.program == course)
    total_leads = (await db.execute(leads_q)).scalar() or 0
    
    pay_q = select(PaymentApplication).where(PaymentApplication.payment_status == "completed")
    pay_q = apply_filters(pay_q, PaymentApplication)
    # Join leads to filter payments by region/course/assigned_to
    if region or course or admin.get("role") == "COUNSELLOR":
        pay_q = pay_q.join(LeadModel, LeadModel.email == PaymentApplication.email)
        if region: pay_q = pay_q.where(LeadModel.campus == region)
        if course: pay_q = pay_q.where(LeadModel.program == course)
        if admin.get("role") == "COUNSELLOR":
            pay_q = pay_q.where(LeadModel.assigned_to == admin["id"])
    
    pay_data = (await db.execute(pay_q)).scalars().all()
    total_payments = len(pay_data)
    total_revenue = sum(p.amount or 0 for p in pay_data)
    
    # Pending payments (attempted but not completed)
    pending_pay_q = apply_filters(select(func.count(PaymentApplication.id)).where(PaymentApplication.payment_status == "attempted"), PaymentApplication)
    pending_payments = (await db.execute(pending_pay_q)).scalar() or 0
    
    # 2. Funnel Data
    contacted_q = apply_filters(select(func.count(LeadModel.id)), LeadModel).where(
        or_(LeadModel.telecall_at != None, LeadModel.whatsapp_at != None, LeadModel.sms_at != None, LeadModel.email_at != None)
    )
    if region: contacted_q = contacted_q.where(LeadModel.campus == region)
    if course: contacted_q = contacted_q.where(LeadModel.program == course)
    total_contacted = (await db.execute(contacted_q)).scalar() or 0
    
    applied_q = apply_filters(select(func.count(LeadModel.id)), LeadModel).where(LeadModel.application_status == "completed")
    if region: applied_q = applied_q.where(LeadModel.campus == region)
    if course: applied_q = applied_q.where(LeadModel.program == course)
    total_applied = (await db.execute(applied_q)).scalar() or 0
    
    funnel = [
        {"stage": "Leads", "count": total_leads},
        {"stage": "Contacted", "count": total_contacted},
        {"stage": "Applied", "count": total_applied},
        {"stage": "Converted", "count": total_payments}
    ]

    # 3. Chart Data (Time series)
    # Monthly Revenue
    monthly_rev_q = apply_filters(select(
        func.to_char(PaymentApplication.created_at, 'YYYY-MM').label("month"),
        func.sum(PaymentApplication.amount).label("revenue")
    ).where(PaymentApplication.payment_status == "completed"), PaymentApplication).group_by("month").order_by("month")
    monthly_rev_rows = (await db.execute(monthly_rev_q)).all()
    monthly_rev_data = [{"name": r.month, "value": float(r.revenue)} for r in monthly_rev_rows]
    
    # Daily Conversions
    daily_conv_q = apply_filters(select(
        cast(PaymentApplication.created_at, Date).label("date"),
        func.count(PaymentApplication.id).label("count")
    ).where(PaymentApplication.payment_status == "completed"), PaymentApplication).group_by("date").order_by("date")
    daily_conv_rows = (await db.execute(daily_conv_q)).all()
    daily_conv_data = [{"name": r.date.isoformat(), "value": int(r.count)} for r in daily_conv_rows]

    # 4. Distribution Data
    # Region-wise Revenue
    region_rev_q = apply_filters(select(
        LeadModel.campus.label("region"),
        func.sum(PaymentApplication.amount).label("revenue")
    ).join(PaymentApplication, LeadModel.email == PaymentApplication.email).where(
        PaymentApplication.payment_status == "completed"
    ), LeadModel).group_by("region")
    region_rev_rows = (await db.execute(region_rev_q)).all()
    region_rev_data = [{"name": r.region or "Unknown", "value": float(r.revenue)} for r in region_rev_rows]
    
    # Payment Mode Distribution
    pay_mode_q = apply_filters(select(
        PaymentApplication.payment_method.label("mode"),
        func.count(PaymentApplication.id).label("count")
    ).where(PaymentApplication.payment_status == "completed"), PaymentApplication).group_by("mode")
    pay_mode_rows = (await db.execute(pay_mode_q)).all()
    pay_mode_data = [{"name": r.mode or "Unknown", "value": int(r.count)} for r in pay_mode_rows]

    # 5. Detailed Revenue Table (Recent 50)
    detailed_table_q = apply_filters(select(
        PaymentApplication, LeadModel.program, LeadModel.campus
    ).outerjoin(LeadModel, LeadModel.email == PaymentApplication.email).where(
        PaymentApplication.payment_status == "completed"
    ), PaymentApplication).order_by(PaymentApplication.created_at.desc()).limit(50)
    table_rows = (await db.execute(detailed_table_q)).all()
    table_data = []
    for p, prog, camp in table_rows:
        table_data.append({
            "name": p.name or "Unknown",
            "course": prog or "N/A",
            "amount": float(p.amount or 0),
            "mode": p.payment_method or "N/A",
            "date": p.created_at.isoformat() if p.created_at else None,
            "status": p.payment_status,
            "txid": p.transaction_id
        })

    return {
        "kpis": {
            "totalLeads": total_leads,
            "paymentsCompleted": total_payments,
            "totalRevenue": float(total_revenue),
            "conversionRate": round((total_payments / total_leads * 100), 2) if total_leads > 0 else 0,
            "averageRevenuePerStudent": round((total_revenue / total_payments), 2) if total_payments > 0 else 0,
            "pendingPayments": pending_payments
        },
        "funnel": funnel,
        "charts": {
            "monthlyRevenue": monthly_rev_data,
            "dailyConversions": daily_conv_data,
            "paymentModes": pay_mode_data,
            "regionRevenue": region_rev_data
        },
        "table": table_data
    }


@app.get("/api/admin/payments", summary="List all payments (admin) – PaymentApplication + legacy payments_all")
async def api_admin_payments(db: AsyncSession = Depends(get_db), admin: Optional[dict] = Depends(get_current_admin_optional)):
    """Returns completed payments for admin's organization."""
    if admin:
        await _log_usage(db, "admin", admin["id"], "payments", "list", organization_id=admin.get("organization_id"))
    out = []
    org_id = admin.get("organization_id") if admin else None
    pa_q = select(PaymentApplication).where(PaymentApplication.payment_status == "completed").order_by(PaymentApplication.id.desc())
    if org_id is not None:
        pa_q = pa_q.where(PaymentApplication.organization_id == org_id)
    pa_result = await db.execute(pa_q)
    for p in pa_result.scalars().all():
        parts = (p.name or "").strip().split(None, 1)
        first_name = parts[0] if parts else ""
        last_name = parts[1] if len(parts) > 1 else ""
        out.append({
            "id": p.id,
            "_id": str(p.id),
            "txid": p.transaction_id or str(p.id),
            "amount": float(p.amount) if p.amount is not None else 0,
            "first_name": first_name,
            "last_name": last_name,
            "email": p.email or "",
            "created_at": p.created_at.isoformat() if p.created_at else None,
        })
    # Legacy payments_all – normalize keys to first_name/last_name so admin frontend matches
    leg_result = await db.execute(select(PaymentModel).order_by(PaymentModel.id.desc()))
    for r in leg_result.scalars().all():
        d = payment_to_dict(r)
        d["first_name"] = getattr(r, "first_name", None) or d.get("firstName")
        d["last_name"] = getattr(r, "last_name", None) or d.get("lastName")
        out.append(d)
    # Sort by created_at desc (newest first); entries without date at end
    def _sort_key(x):
        c = x.get("created_at")
        return (c is None, c or "")
    out.sort(key=_sort_key, reverse=True)
    return out


# ─── Document Retrieval ───────────────────────────────────────────────────────

@app.get("/api/document/{doc_id}", summary="Retrieve a single uploaded document by its DB id (S3 presigned URL or binary stream)")
async def api_get_document(doc_id: int, db: AsyncSession = Depends(get_db)):
    """
    If the document was uploaded to S3 (s3_url is set), returns a 302 redirect
    to a short-lived (60 min) presigned S3 URL so the browser can download it
    directly from S3 — efficient for large files.
    If the document is stored in the DB (data field), streams it directly.
    """
    result = await db.execute(select(DocumentUploadModel).where(DocumentUploadModel.id == doc_id))
    doc = result.scalars().first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    # --- S3 path ---
    if doc.s3_url and USE_S3 and AWS_ACCESS_KEY_ID:
        try:
            s3 = boto3.client(
                "s3",
                aws_access_key_id=AWS_ACCESS_KEY_ID,
                aws_secret_access_key=AWS_SECRET_ACCESS_KEY,
                region_name=AWS_REGION,
            )
            # Extract S3 key from the stored URL
            # URL format: https://{bucket}.s3.{region}.amazonaws.com/{key}
            s3_key = "/".join(doc.s3_url.split("/")[3:])  # everything after host
            presigned = s3.generate_presigned_url(
                "get_object",
                Params={"Bucket": AWS_S3_BUCKET_NAME, "Key": s3_key},
                ExpiresIn=3600,
            )
            return RedirectResponse(url=presigned, status_code=302)
        except ClientError as e:
            raise HTTPException(status_code=500, detail=f"Failed to generate S3 URL: {e}")

    # --- DB path (binary) ---
    if doc.data:
        return Response(
            content=doc.data,
            media_type=doc.content_type or "application/octet-stream",
            headers={"Content-Disposition": f'inline; filename="{doc.filename or "document"}"'},
        )

    raise HTTPException(status_code=404, detail="Document has no data")


@app.get("/api/admin/documents", summary="List all uploaded documents (admin) with S3 or DB info")
async def api_admin_documents(
    lead_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """Returns document metadata for admin viewing. Filter by lead_id to get docs for a specific student."""
    q = select(DocumentUploadModel).order_by(DocumentUploadModel.id.desc())
    if lead_id is not None:
        q = q.where(DocumentUploadModel.lead_id == lead_id)
    result = await db.execute(q)
    docs = result.scalars().all()
    out = []
    for d in docs:
        out.append({
            "id": d.id,
            "file_key": d.file_key,
            "filename": d.filename,
            "content_type": d.content_type,
            "s3_url": d.s3_url,
            "stored_in": "s3" if d.s3_url else "db",
            "lead_id": d.lead_id,
            "upload_batch_id": d.upload_batch_id,
            "created_at": d.created_at.isoformat() if d.created_at else None,
            "download_url": f"/api/document/{d.id}",
        })
    return {"documents": out, "total": len(out)}
