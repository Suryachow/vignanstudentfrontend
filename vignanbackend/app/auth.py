"""
Auth helpers: password hashing and JWT for master panel and admin panel.
Uses bcrypt directly to avoid passlib/bcrypt version compatibility issues
(bcrypt 4.1+ removed __about__ which passlib expected).
"""
import os
from datetime import datetime, timedelta
from typing import Optional

import bcrypt
import jwt

# JWT secret from env; default only for dev
JWT_SECRET = os.getenv("JWT_SECRET", "change-me-in-production-master-admin-secret")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_DAYS = 7


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    if not hashed or not hashed.startswith("$2"):
        return False
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def create_access_token(
    subject: str,
    user_id: int,
    role: str,  # "master" | "admin"
    organization_id: Optional[int] = None,
) -> str:
    expire = datetime.utcnow() + timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS)
    payload = {
        "sub": subject,
        "user_id": user_id,
        "role": role,
        "organization_id": organization_id,
        "exp": expire,
        "iat": datetime.utcnow(),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except Exception:
        return None
