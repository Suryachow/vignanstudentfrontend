"""
Models for the owner/service-provider database (separate from organization DB).
Used when OWNER_DATABASE_URL is set. Owner DB stores: master login and access tokens
shared with organizations. Organization backends validate tokens against this DB
(or via owner validation API).
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import String, Integer, DateTime, Text, Boolean
from sqlalchemy.orm import Mapped, mapped_column

from owner_database import OwnerBase


class OwnerMasterUser(OwnerBase):
    """CRM owner login. Lives only in owner DB."""
    __tablename__ = "master_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)


class AccessToken(OwnerBase):
    """
    Access keys you create and share with organizations. When org admin enters
    this key on their login page, the org backend validates it here and
    auto-creates their org + admin in the organization DB.
    """
    __tablename__ = "access_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    organization_name: Mapped[str] = mapped_column(String(255), nullable=False)
    official_email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_used: Mapped[bool] = mapped_column(Boolean, default=False)  # one-time use optional
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
