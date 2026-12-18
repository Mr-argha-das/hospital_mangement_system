"""Security core tests: phone normalisation, password hashing, OTP helpers, schemas."""
import pytest
from pydantic import ValidationError

from app.core.security import (
    generate_otp,
    get_effective_otp,
    hash_password,
    is_test_phone,
    is_valid_phone,
    normalize_phone,
    verify_password,
)
from app.schemas.auth import SendOtpRequest


# ------------------------------------------------------------ phone
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("9876543210", "9876543210"),
        (" 9876543210 ", "9876543210"),
        ("+91 98765-43210", "9876543210"),
        ("+919876543210", "9876543210"),
        ("91-98765-43210", "9876543210"),
        ("91 98765 43210", "9876543210"),
        ("+91-98765-43210", "9876543210"),
    ],
)
def test_normalize_phone(raw: str, expected: str):
    assert normalize_phone(raw) == expected


def test_is_valid_phone():
    assert is_valid_phone("9876543210")
    assert not is_valid_phone("987654321")       # 9 digit
    assert not is_valid_phone("98765432100")      # 11 digit
    assert not is_valid_phone("98765abc210")      # letters


def test_schema_normalizes_phone():
    req = SendOtpRequest(phone="+91 99999-99999")
    assert req.phone == "9999999999"


@pytest.mark.parametrize("bad", ["12345", "abcdefghij", "+91 99999", ""])
def test_schema_rejects_bad_phone(bad: str):
    with pytest.raises(ValidationError):
        SendOtpRequest(phone=bad)


# ------------------------------------------------------------ passwords
def test_password_hashing_roundtrip():
    plain = "Secret@123"
    hashed = hash_password(plain)
    assert hashed != plain                 # kabhi plain store nahi
    assert plain not in hashed             # hash mein plaintext leak nahi
    assert verify_password(plain, hashed)
    assert not verify_password("wrong-pass", hashed)


def test_verify_password_edge_cases():
    assert not verify_password("x", None)          # OTP-only user (no hash)
    assert not verify_password("x", "not-a-hash")  # corrupt hash -> False, crash nahi


# ------------------------------------------------------------ OTP helpers
def test_generate_otp_is_6_digits():
    otp = generate_otp()
    assert len(otp) == 6 and otp.isdigit()


def test_test_phone_gets_fixed_env_otp():
    # conftest ne TEST_PHONE_NUMBERS=9999999999,8888888888 set kiya hai
    assert is_test_phone("9999999999")
    assert is_test_phone("+91 99999-99999")  # normalise hokar match
    assert not is_test_phone("7777777777")
    assert get_effective_otp("9999999999") == "123456"
    # non-test phone par random 6-digit OTP
    assert len(get_effective_otp("7777777777")) == 6
