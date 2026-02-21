from pydantic import BaseModel, model_validator, field_validator
from datetime import date
from typing import Optional, Any, Literal
import re

class Lead(BaseModel):
    """Both email and phone (pNumber) are required for follow-ups. Strict validation."""
    studentName: str = ""
    pNumber: int  # required, 10-digit
    email: str  # required
    program: str = ""
    specialization: str = ""
    campus: str = ""
    applicationStatus: str = "new"
    callStatus: str = "pending"

    @field_validator("pNumber", mode="before")
    @classmethod
    def pnumber_10_digits(cls, v: Any) -> int:
        if v is None:
            raise ValueError("pNumber (phone) is required")
        s = re.sub(r"\D", "", str(v))
        if len(s) < 10:
            raise ValueError("pNumber must be at least 10 digits")
        return int(s[-10:])

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        if not v or not v.strip() or "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("email must be a valid email address")
        return v.strip().lower()

class Payment(BaseModel):
    """Only addr1, city, state, country, customNote are optional; all other fields are required."""
    key: Optional[str] = None
    txid: str = ""
    amount: float = 0.0
    productInfo: Optional[str] = None
    firstName: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[int] = None
    lastName: Optional[str] = None
    surl: Optional[str] = None
    furl: Optional[str] = None
    hashed: Optional[str] = None
    addr1: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    customNote: Optional[str] = None

    @field_validator("amount")
    @classmethod
    def amount_positive(cls, v: float) -> float:
        if v is None or v <= 0:
            raise ValueError("amount must be positive")
        return v

    @field_validator("phone", mode="before")
    @classmethod
    def phone_10_digits(cls, v: Any) -> Any:
        if v is None:
            return v
        s = str(v).strip()
        if len(re.sub(r"\D", "", s)) < 10:
            raise ValueError("phone must be at least 10 digits")
        return int(re.sub(r"\D", "", s)[-10:]) if s else None

    @model_validator(mode="after")
    def required_txid_amount(self) -> "Payment":
        if not (self.txid and str(self.txid).strip()):
            raise ValueError("txid is required")
        if self.amount is None or self.amount <= 0:
            raise ValueError("amount is required and must be positive")
        return self

class PersonalInfo(BaseModel):
    firstName:str
    lastName:str
    dob:date
    gender:str
    email:str
    studentPh:int
    parentPh:int
    category:str

class PermanentAddress(BaseModel):
    straddr: str
    state: str
    city: str
    pincode: int  # Indian pincode: 6 digits
    country: str

class SecEducation(BaseModel):
    schoolName:str
    board:str
    cgpa:int
    yop:int

class InterDiploma(BaseModel):
    colName:str
    board:str
    stream:str
    hallno:str
    tMarks:int
    percentage:int

class ExamSchedule(BaseModel):
    stuId: str
    eDate: date
    slot: str


# --- Coupon (admin create, student validate) ---

class CouponCreate(BaseModel):
    code: str
    discount: float
    expires_at: Optional[str] = None  # ISO date or datetime string; None = no expiry

    @field_validator("code")
    @classmethod
    def code_non_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("code is required")
        return v.strip().upper()

    @field_validator("discount")
    @classmethod
    def discount_non_negative(cls, v: float) -> float:
        if v is None or v < 0:
            raise ValueError("discount must be >= 0")
        return round(float(v), 2)


class CouponValidateRequest(BaseModel):
    code: str
    email: Optional[str] = None
    phone: Optional[str] = None

    @field_validator("code")
    @classmethod
    def code_non_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("code is required")
        return v.strip().upper()


# --- API schemas (student app /api/*) ---

class PaymentApplicationCreate(BaseModel):
    """phone, email, name, amount, paymentMethod are required. phone 10 digits, email valid, amount > 0."""
    phone: str
    email: str
    name: str
    amount: float
    transactionId: str
    paymentStatus: str = "attempted"
    paymentMethod: str
    coupon_code: Optional[str] = None
    discount_applied: Optional[float] = None

    @field_validator("phone")
    @classmethod
    def phone_10_digits(cls, v: str) -> str:
        if not v or not str(v).strip():
            raise ValueError("phone is required")
        digits = re.sub(r"\D", "", str(v))
        if len(digits) != 10:
            raise ValueError("phone must be 10 digits")
        return digits

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        if not v or not str(v).strip():
            raise ValueError("email is required")
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("email must be a valid email address")
        return v.strip().lower()

    @field_validator("name")
    @classmethod
    def name_required(cls, v: str) -> str:
        if not v or not str(v).strip():
            raise ValueError("name is required")
        return v.strip()

    @field_validator("amount")
    @classmethod
    def amount_positive(cls, v: float) -> float:
        if v is None:
            raise ValueError("amount is required")
        if v <= 0:
            raise ValueError("amount must not be 0 or negative")
        return v

    @field_validator("paymentMethod")
    @classmethod
    def payment_method_required(cls, v: str) -> str:
        if not v or not str(v).strip():
            raise ValueError("paymentMethod is required")
        return v.strip()


class StepCachePayload(BaseModel):
    session_id: str
    user_id: str
    step: str
    data: Optional[dict[str, Any]] = None


# --- OTP (stub for future real SMS/Email providers) ---
class OtpSendRequest(BaseModel):
    type: Literal["email", "phone"]
    email: Optional[str] = None
    phone: Optional[str] = None

    @model_validator(mode="after")
    def require_email_or_phone(self) -> "OtpSendRequest":
        if self.type == "email":
            if not self.email or not str(self.email).strip() or "@" not in self.email or "." not in self.email.split("@")[-1]:
                raise ValueError("valid email is required when type is email")
        else:
            digits = re.sub(r"\D", "", str(self.phone or ""))
            if len(digits) != 10:
                raise ValueError("valid 10-digit phone is required when type is phone")
        return self


class OtpVerifyRequest(BaseModel):
    type: Literal["email", "phone"]
    email: Optional[str] = None
    phone: Optional[str] = None
    code: str

    @model_validator(mode="after")
    def require_email_or_phone_and_code(self) -> "OtpVerifyRequest":
        if not self.code or not str(self.code).strip():
            raise ValueError("code is required")
        if self.type == "email":
            if not self.email or not str(self.email).strip() or "@" not in self.email:
                raise ValueError("valid email is required when type is email")
        else:
            digits = re.sub(r"\D", "", str(self.phone or ""))
            if len(digits) != 10:
                raise ValueError("valid 10-digit phone is required when type is phone")
        return self


# --- PayU payment init ---
class PayUInitRequest(BaseModel):
    amount: float
    firstname: str
    email: str
    phone: str
    productinfo: str = "VSAT Application Fee"

    @field_validator("firstname")
    @classmethod
    def firstname_required(cls, v: str) -> str:
        if not v or not str(v).strip():
            raise ValueError("firstname is required")
        return v.strip()[:50]

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        if not v or not str(v).strip() or "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("email must be a valid email address")
        return v.strip().lower()[:50]

    @field_validator("phone")
    @classmethod
    def phone_10_digits(cls, v: str) -> str:
        digits = re.sub(r"\D", "", str(v))
        if len(digits) != 10:
            raise ValueError("phone must be exactly 10 digits")
        return digits

    @field_validator("amount")
    @classmethod
    def amount_positive(cls, v: float) -> float:
        if v is None or v <= 0:
            raise ValueError("amount must be positive")
        return round(v, 2)


# --- Test payment (no gateway) - for testing without PayU ---
class TestPaymentComplete(BaseModel):
    amount: Optional[float] = 1200.0
    email: Optional[str] = None
    phone: Optional[str] = None
    name: Optional[str] = "Student"
    coupon_code: Optional[str] = None
    discount_applied: Optional[float] = None


# --- Student registration (strict: one email, one phone; program, campus, specialization required) ---
class StudentRegisterPayload(BaseModel):
    """Registration: name, email, phone, program, campus, specialization required. Password optional; if provided, confirm_password must match."""
    name: str
    email: str
    phone: str
    program: str
    campus: str
    specialization: str
    password: Optional[str] = None
    confirm_password: Optional[str] = None

    @field_validator("name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("name is required")
        return v.strip()

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        if not v or not v.strip() or "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("email must be a valid email address")
        return v.strip().lower()

    @field_validator("phone")
    @classmethod
    def phone_10_digits(cls, v: str) -> str:
        digits = re.sub(r"\D", "", str(v))
        if len(digits) != 10:
            raise ValueError("phone must be exactly 10 digits")
        return digits

    @field_validator("program", "campus", "specialization")
    @classmethod
    def required_non_empty(cls, v: str) -> str:
        if v is None or not str(v).strip():
            raise ValueError("program, campus, and specialization are required")
        return v.strip()

    @model_validator(mode="after")
    def password_match(self) -> "StudentRegisterPayload":
        if self.password is not None and str(self.password).strip():
            if self.password != self.confirm_password:
                raise ValueError("password and confirm_password must match")
            if len(self.password) < 8:
                raise ValueError("password must be at least 8 characters")
        return self


# --- Student login with password (same email/phone as registration) ---
class StudentLoginPasswordPayload(BaseModel):
    """Login with email or phone (same as registered) and password."""
    login_id: str  # email or 10-digit phone
    password: str

    @field_validator("password")
    @classmethod
    def password_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("password is required")
        return v


# --- Lead/contact channel update (telecall, whatsapp, sms, email) ---
class LeadContactChannelPayload(BaseModel):
    """Record contact via one channel. Used for leads and other modules."""
    channel: Literal["telecall", "whatsapp", "sms", "email"]


# --- Forgot password: request OTP (by registered email/phone), then reset with OTP ---
class ForgotPasswordRequest(BaseModel):
    """user_type: student (email or phone), admin|master (email only)."""
    user_type: Literal["student", "admin", "master"]
    type: Literal["email", "phone"]
    email: Optional[str] = None
    phone: Optional[str] = None

    @model_validator(mode="after")
    def require_email_or_phone(self) -> "ForgotPasswordRequest":
        if self.user_type in ("admin", "master") and self.type != "email":
            raise ValueError("Admin and master must use email")
        if self.type == "email":
            if not self.email or not str(self.email).strip() or "@" not in self.email or "." not in self.email.split("@")[-1]:
                raise ValueError("Valid email is required")
        else:
            digits = re.sub(r"\D", "", str(self.phone or ""))
            if len(digits) != 10:
                raise ValueError("Valid 10-digit phone is required")
        return self


class ForgotPasswordReset(BaseModel):
    """Verify OTP and set new password. Password updated in DB."""
    user_type: Literal["student", "admin", "master"]
    type: Literal["email", "phone"]
    email: Optional[str] = None
    phone: Optional[str] = None
    code: str
    new_password: str
    confirm_password: str

    @model_validator(mode="after")
    def require_and_match(self) -> "ForgotPasswordReset":
        if self.type == "email":
            if not self.email or not str(self.email).strip() or "@" not in self.email:
                raise ValueError("Valid email is required")
        else:
            digits = re.sub(r"\D", "", str(self.phone or ""))
            if len(digits) != 10:
                raise ValueError("Valid 10-digit phone is required")
        if not self.code or not str(self.code).strip():
            raise ValueError("OTP code is required")
        if not self.new_password or len(self.new_password) < 8:
            raise ValueError("New password must be at least 8 characters")
        if self.new_password != self.confirm_password:
            raise ValueError("New password and confirm password must match")
        return self


# --- Student phase recording (registration → login → payment → application) ---
class StudentPhasePayload(BaseModel):
    email: str  # required for follow-ups
    phone: str  # required for follow-ups
    phase: str  # "registration" | "login" | "payment" | "application"

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        if not v or not v.strip() or "@" not in v:
            raise ValueError("email is required and must be valid")
        return v.strip().lower()

    @field_validator("phone")
    @classmethod
    def phone_10_digits(cls, v: str) -> str:
        digits = re.sub(r"\D", "", str(v))
        if len(digits) != 10:
            raise ValueError("phone must be 10 digits")
        return digits

    @field_validator("phase")
    @classmethod
    def phase_one_of(cls, v: str) -> str:
        if v not in ("registration", "login", "payment", "application"):
            raise ValueError("phase must be one of: registration, login, payment, application")
        return v


# --- Full application submit (student app final submit → persist to DB) ---
class ApplicationSubmitPersonal(BaseModel):
    """Essential fields required; no optional for name, email, phone."""
    firstName: str = ""
    lastName: str = ""
    email: str = ""
    phone: str = ""
    dob: Optional[str] = None
    gender: Optional[str] = None
    category: Optional[str] = None
    parentPhone: Optional[str] = None

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        if not v or not v.strip() or "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("email must be a valid email address")
        return v.strip().lower()

    @field_validator("phone")
    @classmethod
    def phone_10_digits(cls, v: str) -> str:
        digits = re.sub(r"\D", "", str(v))
        if len(digits) != 10:
            raise ValueError("phone must be exactly 10 digits")
        return digits

    @field_validator("parentPhone", mode="before")
    @classmethod
    def parent_phone_optional_10_digits(cls, v: Any) -> Optional[str]:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        digits = re.sub(r"\D", "", str(v))
        if len(digits) != 10:
            raise ValueError("parentPhone must be exactly 10 digits when provided")
        return digits


class ApplicationSubmitAddress(BaseModel):
    street: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    country: Optional[str] = None


class ApplicationSubmitEducation(BaseModel):
    sscName: Optional[str] = None
    board: Optional[str] = None
    Marks: Optional[str] = None
    xYearOfPassing: Optional[str] = None
    schoolName: Optional[str] = None
    interBoard: Optional[str] = None
    interStream: Optional[str] = None
    interHallTicket: Optional[str] = None
    interMarks: Optional[str] = None
    percentage: Optional[str] = None
    educationType: Optional[str] = None
    polytechnicCollege: Optional[str] = None
    polytechnicBoard: Optional[str] = None
    polytechnicPercentage: Optional[str] = None


class ApplicationSubmitExamSchedule(BaseModel):
    date: Optional[str] = None
    time: Optional[str] = None


class ApplicationSubmitUgEducation(BaseModel):
    university: Optional[str] = None
    college: Optional[str] = None
    degreeType: Optional[str] = None
    specialization: Optional[str] = None
    yearOfPassing: Optional[str] = None
    cgpa: Optional[str] = None


class ApplicationSubmitPgEducation(BaseModel):
    university: Optional[str] = None
    college: Optional[str] = None
    degreeType: Optional[str] = None
    specialization: Optional[str] = None
    yearOfPassing: Optional[str] = None
    cgpa: Optional[str] = None


class ApplicationSubmitPayload(BaseModel):
    """email and phone required at top level for binding and deduplication."""
    email: str = ""
    phone: str = ""
    personal: Optional[ApplicationSubmitPersonal] = None
    address: Optional[ApplicationSubmitAddress] = None
    education: Optional[ApplicationSubmitEducation] = None
    ugEducation: Optional[ApplicationSubmitUgEducation] = None
    pgEducation: Optional[ApplicationSubmitPgEducation] = None
    examSchedule: Optional[ApplicationSubmitExamSchedule] = None
    documents: Optional[dict[str, Any]] = None

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        if not v or not v.strip() or "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("email must be a valid email address")
        return v.strip().lower()

    @field_validator("phone")
    @classmethod
    def phone_10_digits(cls, v: str) -> str:
        digits = re.sub(r"\D", "", str(v))
        if len(digits) != 10:
            raise ValueError("phone must be exactly 10 digits")
        return digits


# --- Master panel & admin auth ---

class MasterLoginRequest(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        if not v or not v.strip() or "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("email must be a valid email address")
        return v.strip().lower()

    @field_validator("password")
    @classmethod
    def password_required(cls, v: str) -> str:
        if not v or not str(v).strip():
            raise ValueError("password is required")
        return v


class AdminLoginRequest(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        if not v or not v.strip() or "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("email must be a valid email address")
        return v.strip().lower()

    @field_validator("password")
    @classmethod
    def password_required(cls, v: str) -> str:
        if not v or not str(v).strip():
            raise ValueError("password is required")
        return v


class RequestAccessPayload(BaseModel):
    """Organization requests admin access (official email). official_email must contain @."""
    organization_name: str = ""
    official_email: str

    @field_validator("official_email")
    @classmethod
    def official_email_valid(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("official_email is required")
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("official_email must be a valid email address")
        return v.strip().lower()


class AdminUserCreate(BaseModel):
    """Master creates an admin user for an organization."""
    organization_id: int
    email: str
    password: str
    name: Optional[str] = None
    role: str = "SUPER_ADMIN"

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        if not v or not v.strip() or "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("email must be a valid email address")
        return v.strip().lower()

    @field_validator("password")
    @classmethod
    def password_required(cls, v: str) -> str:
        if not v or not str(v).strip():
            raise ValueError("password is required")
        if len(v) < 8:
            raise ValueError("password must be at least 8 characters")
        return v


class CounsellorCreate(BaseModel):
    """Super Admin creates a counsellor in their organization."""
    email: str
    password: Optional[str] = None
    name: Optional[str] = None

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        if not v or not v.strip() or "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("email must be a valid email address")
        return v.strip().lower()

    @field_validator("password")
    @classmethod
    def password_optional(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        if not str(v).strip():
             return None
        if len(v) < 8:
            raise ValueError("password must be at least 8 characters")
        return v


class AdminUserUpdate(BaseModel):
    password: Optional[str] = None
    name: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None


class AdminRequestReview(BaseModel):
    """Master approves or rejects a request."""
    status: Literal["approved", "rejected"]
    notes: Optional[str] = None


class AccessKeyLoginRequest(BaseModel):
    """Admin login using access key (token) shared by owner. Validated against owner DB."""
    access_key: str


class ValidateAccessKeyResponse(BaseModel):
    """Response from owner validation: valid token yields org details."""
    valid: bool
    organization_name: Optional[str] = None
    official_email: Optional[str] = None


class AdminLoginBody(BaseModel):
    """Admin login: either email+password or access_key (token from owner)."""
    email: Optional[str] = None
    password: Optional[str] = None
    access_key: Optional[str] = None


class AccessTokenCreate(BaseModel):
    """Create an access token for an organization (owner DB)."""
    organization_name: str
    official_email: str
    notes: Optional[str] = None


class SendTokenEmailBody(BaseModel):
    """Optional override for send-email: use this address instead of token's official_email."""
    to_email: Optional[str] = None


class OrganizationCreate(BaseModel):
    name: str
    official_email: str
    domain: Optional[str] = None
    status: str = "active"

    @field_validator("official_email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        if not v or not v.strip() or "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("official_email must be a valid email address")
        return v.strip().lower()

class OrganizationUpdate(BaseModel):
    name: Optional[str] = None
    official_email: Optional[str] = None
    domain: Optional[str] = None
    status: Optional[str] = None

    @field_validator("official_email")
    @classmethod
    def email_valid(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        if not v or not v.strip() or "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("official_email must be a valid email address")
        return v.strip().lower()