"""Public settings (prefix /settings) — bina auth ke (client boot screen).
Sirf PUBLIC cheezein: onboarding-payment flag + joining fee amount."""
from fastapi import APIRouter

from app.core.config import settings
from app.models.settings import get_site_settings

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/public")
def public_settings() -> dict:
    site = get_site_settings()
    return {
        # client ko batata hai ki joining fee zaruri hai (env switch)
        "require_onboarding_payment": settings.REQUIRE_ONBOARDING_PAYMENT,
        "joining_fee_amount": int(site.joining_fee_amount or 0),  # PAISE
        "company_name": site.company_name,
    }
