"""
Application configuration from environment variables.
Loads .env from the project root if present (vignanCRM-main/vignanCRM-main).
"""
import os
from pathlib import Path
from typing import List, Optional

# Load .env from backend root (parent of app/)
_root = Path(__file__).resolve().parent.parent
_dotenv = _root / ".env"
if _dotenv.exists():
    from dotenv import load_dotenv
    load_dotenv(_dotenv)

# Database
DATABASE_URL: str = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://postgres:admin123@localhost:5432/nitin_crm"
)

# Sync URL for migrations / pandas (optional)
DATABASE_URL_SYNC: str = os.getenv(
    "DATABASE_URL_SYNC",
    "postgresql://postgres:admin123@localhost:5432/nitin_crm"
)

# Server
API_HOST: str = os.getenv("API_HOST", "0.0.0.0")
API_PORT: int = int(os.getenv("API_PORT", "8000"))
DEBUG: bool = os.getenv("DEBUG", "false").lower() == "true"

# CORS: allow frontend origins (comma-separated in production)
# Set CORS_PERMISSIVE=false and restrict CORS_ORIGINS once payment module is complete (safety after PayU).
CORS_PERMISSIVE: bool = os.getenv("CORS_PERMISSIVE", "true").lower() == "true"
# 5173/5176 = landing, 5174 = admin, 5175 = student (or set CORS_ORIGINS env for production)
CORS_ORIGINS: List[str] = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://localhost:5174,http://localhost:5175,http://localhost:5176,http://localhost:5178,"
        "http://127.0.0.1:5173,http://127.0.0.1:5174,http://127.0.0.1:5175,http://127.0.0.1:5176,http://127.0.0.1:5178"
    ).replace(" ", "").split(",")
    if origin.strip()
]

# Upload
MAX_UPLOAD_SIZE_MB: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "10"))

# PayU Payment Gateway
PAYU_MERCHANT_KEY: str = os.getenv("PAYU_MERCHANT_KEY", "MTjepT")
PAYU_MERCHANT_SALT: str = os.getenv("PAYU_MERCHANT_SALT", "PWWXju4D2xJ1pw1RLzxoawRUzTCB1dKu")
PAYU_PAYMENT_URL: str = os.getenv("PAYU_PAYMENT_URL", "https://secure.payu.in/_payment")
# Base URL of this API (for callback URLs). e.g. http://localhost:8000
API_BASE_URL: str = os.getenv("API_BASE_URL", "http://localhost:8000").rstrip("/")
# Student app URL (for landing redirect and payment return). Set by dev launcher or .env.
STUDENT_APP_URL: str = os.getenv("STUDENT_APP_URL", "http://localhost:5175").rstrip("/")
# Frontend URL where user is redirected after PayU callback (payment-process page)
FRONTEND_PAYMENT_RETURN_URL: str = os.getenv("FRONTEND_PAYMENT_RETURN_URL", f"{STUDENT_APP_URL}/payment-process").rstrip("/")

# Email (SMTP) – OTP emails and counsellor invite emails. For Google SMTP: SMTP_HOST=smtp.gmail.com,
# SMTP_PORT=587, SMTP_USE_TLS=true, SMTP_USER=your@gmail.com, SMTP_PASSWORD=app password (not account password).
SMTP_HOST: str = os.getenv("SMTP_HOST", "")
SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER: str = os.getenv("SMTP_USER", "")
SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM: str = os.getenv("SMTP_FROM", "")
SMTP_USE_TLS: bool = os.getenv("SMTP_USE_TLS", "true").lower() == "true"
# If SMTP not configured, OTP is still stored in DB; counsellor account is created but invite email is not sent.
OTP_EXPIRY_MINUTES: int = int(os.getenv("OTP_EXPIRY_MINUTES", "10"))

# Jio Telecom SMS (Jiocx API) – for live mobile OTP. Ref: OTP_Module_Project (Django).
# Set all JIO_* variables in .env (see .env.example). SMS won't be sent if username/password missing.
JIO_SMS_URL: str = os.getenv("JIO_SMS_URL", "https://smsapi.jiocx.com/apggw/vignans/sms/v1/send").strip()
JIO_SMS_USERNAME: str = os.getenv("JIO_SMS_USERNAME", "").strip()
JIO_SMS_PASSWORD: str = os.getenv("JIO_SMS_PASSWORD", "").strip()
JIO_SENDER_ID: str = os.getenv("JIO_SENDER_ID", "VIGNAN").strip()
JIO_DLT_ENTITY_ID: str = os.getenv("JIO_DLT_ENTITY_ID", "").strip()
JIO_DLT_TEMPLATE_ID: str = os.getenv("JIO_DLT_TEMPLATE_ID", "").strip()
JIO_DOMAIN_ID: str = os.getenv("JIO_DOMAIN_ID", "devcx").strip()

# --- Owner / service-provider database (separate from organization DB) ---
# Set OWNER_DATABASE_URL when running the owner backend (your local machine). Master panel and
# access-token validation use this DB. Organization backends (cloud) do NOT set this; they set
# OWNER_VALIDATION_API_URL to call your owner API instead.
OWNER_DATABASE_URL: str = os.getenv(
    "OWNER_DATABASE_URL",
    "",  # e.g. postgresql+asyncpg://postgres:admin123@localhost:5432/crm_owner
).strip()

# For org backend (cloud): URL of owner's validation API. When admin logs in with access_key,
# org backend calls this to validate the key. Owner must expose this (e.g. ngrok or VPS).
OWNER_VALIDATION_API_URL: str = os.getenv("OWNER_VALIDATION_API_URL", "").rstrip("/")

# JWT (auth.py uses JWT_SECRET; auth_admin.py uses these for compatibility)
JWT_SECRET_KEY: str = os.getenv("JWT_SECRET", os.getenv("JWT_SECRET_KEY", "change-me-in-production"))
JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM", "HS256")
JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", "10080"))  # 7 days

# Multi-tenant: default organization for student self-registration when no org context.
DEFAULT_ORGANIZATION_ID: Optional[int] = int(os.getenv("DEFAULT_ORGANIZATION_ID")) if os.getenv("DEFAULT_ORGANIZATION_ID", "").strip().isdigit() else None

# --- S3 Storage ---
AWS_ACCESS_KEY_ID: str = os.getenv("AWS_ACCESS_KEY_ID", "")
AWS_SECRET_ACCESS_KEY: str = os.getenv("AWS_SECRET_ACCESS_KEY", "")
AWS_S3_BUCKET_NAME: str = os.getenv("AWS_S3_BUCKET_NAME", "vignan-admissions-docs")
AWS_REGION: str = os.getenv("AWS_REGION", "ap-south-1")
USE_S3: bool = os.getenv("USE_S3", "false").lower() == "true"
