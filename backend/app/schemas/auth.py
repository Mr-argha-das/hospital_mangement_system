"""Auth ke liye Pydantic schemas — saari input validation yahin (rule 7)."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from app.core.security import is_valid_phone, normalize_phone


class PhoneSchema(BaseModel):
    """Har phone input yahan se guzarta hai — normalize + 10-digit check."""

    phone: str

    @field_validator("phone", mode="after")
    @classmethod
    def _validate_phone(cls, v: str) -> str:
        phone = normalize_phone(v)
        if not is_valid_phone(phone):
            raise ValueError("Phone must be a valid 10-digit number")
        return phone


class SendOtpRequest(PhoneSchema):
    pass


class VerifyOtpRequest(PhoneSchema):
    otp: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class LoginPasswordRequest(PhoneSchema):
    password: str


class ResetPasswordRequest(PhoneSchema):
    otp: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    new_password: str = Field(min_length=8)


class UpdatePasswordRequest(BaseModel):
    # Agar user ke paas pehle se password hai to purana verify hota hai;
    # OTP-only user (no hash) token possession se naya password set kar sakta hai.
    old_password: str = ""
    new_password: str = Field(min_length=8)


class UserOut(BaseModel):
    id: str
    phone: str
    role: str
    name: Optional[str] = None
    father_name: Optional[str] = None
    email: Optional[str] = None
    is_active: bool
    admin_role_name: Optional[str] = None
    admin_permissions: list[str] = []
    last_login: Optional[datetime] = None
    created_at: Optional[datetime] = None

    @classmethod
    def from_user(cls, user) -> "UserOut":
        # password_hash / OTP kabhi response mein nahi jaate
        return cls(
            id=str(user.id),
            phone=user.phone,
            role=user.role,
            name=user.name,
            father_name=user.father_name,
            email=user.email,
            is_active=bool(user.is_active),
            admin_role_name=user.admin_role_name,
            admin_permissions=list(user.admin_permissions or []),
            last_login=user.last_login,
            created_at=user.created_at,
        )


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class MessageResponse(BaseModel):
    detail: str


class PermissionsOut(BaseModel):
    role: str
    super_admin: bool
    modules: list[str]  # 26 modules
    allowed: list[str]  # is user ke liye allowed
