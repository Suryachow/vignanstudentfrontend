"""
SQLAlchemy models for PostgreSQL.
"""
from datetime import datetime, date
from typing import Optional
from sqlalchemy import String, Integer, BigInteger, Float, Date, DateTime, Text, Boolean, LargeBinary, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class Lead(Base):
    """Student prospect (lead). Multi-tenant: belongs to one organization."""
    __tablename__ = "leads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)  # tenant isolation
    student_name: Mapped[str] = mapped_column(String(255), nullable=True)
    p_number: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)  # 10-digit; unique per org in practice
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)  # required
    program: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    specialization: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    campus: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    application_status: Mapped[str] = mapped_column(String(50), default="new")
    call_status: Mapped[str] = mapped_column(String(50), default="Pending")
    lead_type: Mapped[str] = mapped_column(String(50), default="Online")
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)
    password_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    telecall_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    whatsapp_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    sms_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    email_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    assigned_to: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("admin_users.id"), nullable=True)
    assigned_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    assignment_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)  # auto | manual


class Payment(Base):
    __tablename__ = "payments_all"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    txid: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    amount: Mapped[float] = mapped_column(Float, nullable=True)
    product_info: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    first_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    phone: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    last_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    surl: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    furl: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    hashed: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    addr1: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    state: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    country: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    custom_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)


class PaymentApplication(Base):
    """Student payment attempts and completions. Multi-tenant: organization_id for isolation."""
    __tablename__ = "payment_applications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)  # tenant isolation
    phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    amount: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    transaction_id: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    payment_status: Mapped[str] = mapped_column(String(50), default="attempted")  # attempted | completed
    payment_method: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    payment_data: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)
    telecall_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    whatsapp_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    sms_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    email_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    assigned_to: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("admin_users.id"), nullable=True)



class PersonalInfo(Base):
    __tablename__ = "personal_info"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    first_name: Mapped[str] = mapped_column(String(255), nullable=False)
    last_name: Mapped[str] = mapped_column(String(255), nullable=False)
    dob: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    gender: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    student_ph: Mapped[int] = mapped_column(BigInteger, nullable=False)
    parent_ph: Mapped[int] = mapped_column(BigInteger, nullable=False)
    category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    lead_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("leads.id"), nullable=True, index=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)
    telecall_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    whatsapp_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    sms_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    email_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class PermanentAddress(Base):
    __tablename__ = "personal_address"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    straddr: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    state: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    pincode: Mapped[int] = mapped_column(Integer, nullable=False)
    country: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    lead_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("leads.id"), nullable=True, index=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)


class SecEducation(Base):
    __tablename__ = "secondary_education"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    board: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    cgpa: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    yop: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    lead_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("leads.id"), nullable=True, index=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)


class InterDiploma(Base):
    __tablename__ = "inter_diploma"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    col_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    board: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    stream: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    hallno: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    t_marks: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    percentage: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)  # Changed to String for flexibility
    lead_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("leads.id"), nullable=True, index=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)


class UgEducation(Base):
    __tablename__ = "ug_education"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    university: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    college: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    degree_type: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    specialization: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    yop: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cgpa: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    lead_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("leads.id"), nullable=True, index=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)


class PgEducation(Base):
    __tablename__ = "pg_education"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    university: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    college: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    degree_type: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    specialization: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    yop: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cgpa: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    lead_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("leads.id"), nullable=True, index=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)


class ExamSchedule(Base):
    __tablename__ = "exam_schedule"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    stu_id: Mapped[str] = mapped_column(String(255), nullable=False)
    e_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    slot: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)


class StepCache(Base):
    """Cache for application form steps (/api/step/ and /api/step/cache/)."""
    __tablename__ = "step_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(255), nullable=False)
    user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    step: Mapped[str] = mapped_column(String(100), nullable=False)
    data: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Coupon(Base):
    """Coupons: org-scoped; only admin (SUPER_ADMIN) creates/deletes. Counsellor can view list and see coupon applied on lead."""
    __tablename__ = "coupons"
    __table_args__ = (UniqueConstraint("organization_id", "code", name="uq_coupons_org_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    discount: Mapped[float] = mapped_column(Float, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)


class DocumentUpload(Base):
    """Educational documents (replaces GridFS)."""
    __tablename__ = "education_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_key: Mapped[str] = mapped_column(String(50), nullable=False)  # image1, pdf1, etc.
    filename: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    content_type: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    data: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)
    s3_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    upload_batch_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    lead_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("leads.id"), nullable=True, index=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)


class OtpStore(Base):
    """OTP codes for email/phone verification. Stored in DB and optionally sent via SMTP."""
    __tablename__ = "otp_store"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    code: Mapped[str] = mapped_column(String(10), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)


# --- Master panel & org admin (same DB, separate tables) ---

class MasterUser(Base):
    """CRM owner: only you log in here to approve orgs and manage admins."""
    __tablename__ = "master_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)


class Organization(Base):
    """Tenants (organizations). Subscription lifecycle: active | expired | trial."""
    __tablename__ = "organizations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    official_email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    domain: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="active")  # active | suspended
    subscription_status: Mapped[str] = mapped_column(String(50), default="active")  # active | expired | trial
    subscription_plan: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    subscription_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AdminRequest(Base):
    """Request for admin access from an organization (official email); you approve in master panel."""
    __tablename__ = "admin_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_name: Mapped[str] = mapped_column(String(255), nullable=False)
    official_email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(50), default="pending")  # pending | approved | rejected
    requested_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)
    reviewed_by_master_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # no FK: master may be in owner DB
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class AdminUser(Base):
    """Per-organization admin users; created/approved by master. Used for real admin panel login."""
    __tablename__ = "admin_users"
    __table_args__ = (UniqueConstraint("organization_id", "email", name="uq_admin_users_org_email"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(Integer, ForeignKey("organizations.id"), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    role: Mapped[str] = mapped_column(String(50), default="SUPER_ADMIN")  # SUPER_ADMIN: full access; COUNSELLOR: telecaller/counsellor, no uploads
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class UsageLog(Base):
    """Track admin/master feature usage for monitoring."""
    __tablename__ = "usage_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_type: Mapped[str] = mapped_column(String(20), nullable=False)  # master | admin
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)  # master_users.id or admin_users.id
    organization_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("organizations.id"), nullable=True)
    feature: Mapped[str] = mapped_column(String(100), nullable=False)  # e.g. dashboard, leads, applications
    action: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)  # view, create, export, etc.
    metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)


class FollowUp(Base):
    """Follow-up / call planner: scheduled follow-ups for leads. Scoped by organization; counsellor sees only own."""
    __tablename__ = "follow_ups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    lead_id: Mapped[int] = mapped_column(Integer, ForeignKey("leads.id"), nullable=False, index=True)
    assigned_to: Mapped[int] = mapped_column(Integer, ForeignKey("admin_users.id"), nullable=False, index=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | completed | cancelled
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
