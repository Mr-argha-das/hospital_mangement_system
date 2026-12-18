"""Security core: password hashing (passlib pbkdf2_sha256), JWT HS256, phone normalisation.

Rule: passwords KABHI plain text mein store/compare nahi hote.
Rule: har phone lookup isi file ke normalize_phone() se guzarta hai.
"""
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from jose import jwt
from passlib.context import CryptContext

from app.core.config import settings

# pbkdf2_sha256 pure-Python hai — bcrypt jaisi system 'crypt' dependency nahi chahiye
pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, password_hash: str | None) -> bool:
    """Hash ke against hi verify — plain comparison kabhi nahi."""
    if not password_hash:
        return False
    try:
        return pwd_context.verify(plain_password, password_hash)
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------- phone
def normalize_phone(raw: str) -> str:
    """Single source of truth: strip, +91/91 hatao, spaces aur dashes hatao."""
    phone = (raw or "").strip()
    phone = phone.replace(" ", "").replace("-", "")
    if phone.startswith("+91"):
        phone = phone[3:]
    elif phone.startswith("91") and len(phone) == 12:
        # bina '+' country code: 91 + 10-digit Indian mobile
        phone = phone[2:]
    return phone


def is_valid_phone(phone: str) -> bool:
    return phone.isdigit() and len(phone) == 10


def is_test_phone(phone: str) -> bool:
    # Rule 4: input bhi normalize hokar hi compare hota hai
    normalized = normalize_phone(phone)
    return normalized in {normalize_phone(p) for p in settings.test_phone_list}


# ---------------------------------------------------------------- OTP
def generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def get_effective_otp(phone: str) -> str:
    """Test phones par env ka fixed OTP (dev convenience), baaki random."""
    if is_test_phone(phone):
        return settings.TEST_OTP
    return generate_otp()


# ---------------------------------------------------------------- JWT
def create_access_token(user: Any) -> str:
    """HS256 token: sub (user id), role, tv = token_version (kill-switch)."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "tv": int(user.token_version or 0),
        "iat": now,
        "exp": now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    """Valid/expiry check. Galat/expired token par jose JWTError raise karta hai."""
    return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
