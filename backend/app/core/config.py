"""Centralised settings — sab config env vars se (ya .env se), code mein koi secret nahi."""
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # .env file CWD (backend/) se padhi jayegi; env vars .env ko override karti hain
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- App ---
    APP_NAME: str = "WeCare HMS"
    ENVIRONMENT: str = "development"  # development | test | production

    # --- MongoDB ---
    MONGO_URI: str  # required — .env.example dekho
    MONGO_DB_NAME: str = "wecare"

    # --- JWT (HS256, 24h) ---
    JWT_SECRET: str = Field(min_length=16)  # required, kam se kam 16 chars
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440  # 24 ghante

    # --- Default super admin (boot par banta hai, password hamesha hashed) ---
    DEFAULT_ADMIN_PHONE: str = "9000000001"
    DEFAULT_ADMIN_NAME: str = "Super Admin"
    DEFAULT_ADMIN_PASSWORD: str = Field(min_length=8)

    # --- OTP ---
    OTP_EXPIRE_MINUTES: int = 10
    TEST_PHONE_NUMBERS: str = ""  # comma-separated dev phones
    TEST_OTP: str = "123456"      # test phones ko milne wala fixed OTP

    # --- SMS provider (Phase 4; abhi khali) ---
    SMS_API_KEY: str = ""
    SMS_SENDER_ID: str = ""

    # --- Face attendance (Phase 3) ---
    # mock = deterministic, zero-ML (dev/tests); opencv = primary engine (Haar cascade,
    # offline); api = external service (FACE_API_URL zaruri). Prod mein opencv karein.
    FACE_ENGINE: Literal["opencv", "api", "mock"] = "opencv"
    # Match threshold — abhi default, real data se tune hoga (docs/face-attendance.md)
    FACE_MATCH_THRESHOLD: float = 0.85
    # Max image size (bytes) — default 2 MB
    FACE_MAX_IMAGE_BYTES: int = 2 * 1024 * 1024
    # API engine config (sirf FACE_ENGINE=api par zaruri)
    FACE_API_URL: str = ""
    FACE_API_KEY: str = ""

    # --- Attendance GPS ---
    # Punch duty-ke coordinates ke itne radius ke andar hi hona chahiye
    ATTENDANCE_RADIUS_METERS: float = 300.0

    # --- Payments (Phase 4) — key_id PUBLIC hai, secret kabhi log/response nahi ---
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    # Webhook signature secret — blank ho to RAZORPAY_KEY_SECRET se verify hota hai
    RAZORPAY_WEBHOOK_SECRET: str = ""
    # Client ko batata hai ki joining fee zaruri hai (GET /settings/public)
    REQUIRE_ONBOARDING_PAYMENT: bool = False
    # SiteSettings singleton ka seed (PAISE) — admin baad mein change karega
    JOINING_FEE_AMOUNT_PAISE: int = 0

    # --- FCM (Phase 4) — path to service-account JSON; khali = dev no-op ---
    FIREBASE_CREDENTIALS: str = ""

    # --- Admin panel (Phase 5) ---
    # Cookie Secure flag — local dev par False (http), prod mein env se true
    COOKIE_SECURE: bool = False
    ADMIN_SESSION_MAX_AGE: int = 86400  # 24h (spec)

    # --- Module visibility flags (UI layer only; code intact) ---
    # false = sidebar se gayab + direct URL 404 + dashboard money widgets gayab.
    # true = wapas sab kuch. Salary hamesha visible (revenue metric nahi).
    ADMIN_SHOW_BILLING: bool = False
    ADMIN_SHOW_PAYMENTS: bool = False

    # --- CORS ---
    CORS_ORIGINS: str = "*"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def test_phone_list(self) -> list[str]:
        return [p.strip() for p in self.TEST_PHONE_NUMBERS.split(",") if p.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
