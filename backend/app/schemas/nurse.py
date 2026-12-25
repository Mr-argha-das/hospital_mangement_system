"""Nurse ke liye Pydantic schemas (saari input validation)."""
from typing import Optional

from pydantic import BaseModel, Field, field_validator

# ObjectId hex pattern — body ids ke liye
OID = r"^[0-9a-fA-F]{24}$"


def _normalize_gender(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    normalized = value.strip().upper()
    if normalized not in {"MALE", "FEMALE", "OTHER"}:
        raise ValueError("Gender must be Male, Female, or Other")
    return normalized


class BankIn(BaseModel):
    account_holder_name: Optional[str] = None
    bank_name: Optional[str] = None
    branch_name: Optional[str] = None
    account_number: Optional[str] = None
    ifsc_code: Optional[str] = None
    upi_id: Optional[str] = None


class NurseSelfSignup(BaseModel):
    """Public multi-step signup — phone required, baaki sab optional (partial save chal sakta hai).
    Schema ke base se phone normalize + 10-digit validate hota hai (rule 4)."""

    phone: str
    name: Optional[str] = None
    father_name: Optional[str] = None
    email: Optional[str] = None
    password: Optional[str] = Field(default=None, min_length=8)  # nahi diya to OTP login
    nurse_type: Optional[str] = None
    gender: Optional[str] = Field(default=None, max_length=20)
    permanent_address: Optional[str] = Field(default=None, max_length=500)
    alternative_address: Optional[str] = Field(default=None, max_length=500)
    # documents step
    qualification_docs: Optional[list[str]] = None
    experience_docs: Optional[list[str]] = None
    medical_docs: Optional[list[str]] = None
    police_docs: Optional[list[str]] = None
    # aadhaar step
    aadhaar_front: Optional[str] = None
    aadhaar_back: Optional[str] = None
    aadhaar_number: Optional[str] = None
    # photo / bank
    profile_photo: Optional[str] = None
    bank: Optional[BankIn] = None

    @field_validator("gender")
    @classmethod
    def _validate_gender(cls, value: str | None) -> str | None:
        return _normalize_gender(value)

    @field_validator("phone", mode="after")
    @classmethod
    def _validate_phone(cls, v: str) -> str:
        from app.core.security import is_valid_phone, normalize_phone

        phone = normalize_phone(v)
        if not is_valid_phone(phone):
            raise ValueError("Phone must be a valid 10-digit number")
        return phone


class NurseSelfSignupUpdate(BaseModel):
    """Partial update — admin-set fields (verification_status, aadhaar_verified,
    digital_signature_verify, police_verification_status) is schema mein hain hi nahi,
    to client bhej bhi sake to ignore ho jayenge."""

    name: Optional[str] = None
    father_name: Optional[str] = None
    email: Optional[str] = None
    nurse_type: Optional[str] = None
    gender: Optional[str] = Field(default=None, max_length=20)
    permanent_address: Optional[str] = Field(default=None, max_length=500)
    alternative_address: Optional[str] = Field(default=None, max_length=500)
    qualification_docs: Optional[list[str]] = None
    experience_docs: Optional[list[str]] = None
    medical_docs: Optional[list[str]] = None
    police_docs: Optional[list[str]] = None
    aadhaar_front: Optional[str] = None
    aadhaar_back: Optional[str] = None
    aadhaar_number: Optional[str] = None
    profile_photo: Optional[str] = None
    bank: Optional[BankIn] = None

    @field_validator("gender")
    @classmethod
    def _validate_gender(cls, value: str | None) -> str | None:
        return _normalize_gender(value)


class ConsentSign(BaseModel):
    """Consent sign — teeno accepted flags TRUE hone chahiye (warna 422)."""

    shift_type: str = Field(min_length=1)
    duty_hours: float = Field(gt=0)
    salary: float = Field(ge=0)
    payment_mode: str = Field(min_length=1)
    salary_date: str = Field(min_length=1)
    accepted_terms: bool
    accepted_duty: bool
    accepted_payment: bool
    signature: str = Field(min_length=1)  # signature image (base64 ya path)

    @field_validator("accepted_terms", "accepted_duty", "accepted_payment")
    @classmethod
    def _must_accept(cls, v: bool) -> bool:
        if not v:
            raise ValueError("All acceptance flags must be true")
        return v


class VisitCreate(BaseModel):
    patient_id: str = Field(pattern=OID)
    note: Optional[str] = None


class LocationUpdate(BaseModel):
    """Background location ping (Phase 3: sirf checked-in nurse ki chalti hai)."""

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy: float = Field(ge=0)


class AdvanceRequest(BaseModel):
    amount: int = Field(gt=0)  # INTEGER PAISE (rule 5) — ₹50 = 5000
