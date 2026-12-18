"""SMS helper — Phase 1 STUB.

Phase 1 mein sirf test phones chalte hain (env: TEST_PHONE_NUMBERS + TEST_OTP),
isliye real SMS ki zarurat nahi. Real provider (MSG91/TextLocal wagarah)
Phase 4 mein yahin par aayega.

Rule: OTP ya koi secret log/return KABHI nahi hota.
"""
import logging

from app.core.config import settings

logger = logging.getLogger("wecare.sms")


def send_otp_sms(phone: str, otp: str) -> None:
    if not settings.SMS_API_KEY:
        if settings.ENVIRONMENT == "production":
            # Production mein SMS provider ke bina OTP login toot jayega — fail loud
            raise RuntimeError("SMS provider not configured (SMS_API_KEY missing)")
        # Dev/test: OTP env wala TEST_OTP hai, SMS skip safe hai
        logger.info(
            "OTP SMS skipped (no SMS_API_KEY) for phone ending %s", phone[-4:] if phone else ""
        )
        return

    # SMS_API_KEY set hai par provider integration Phase 4 mein aayega
    logger.warning("SMS_API_KEY present but provider integration pending (phase 4)")
