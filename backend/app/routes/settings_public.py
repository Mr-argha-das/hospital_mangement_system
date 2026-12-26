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
        "company_address": site.company_address or "",
        "company_phone": site.company_phone or "",
        "company_email": site.company_email or "",
        "logo_url": site.logo_path or None,
        "about_html": site.about_html or "",
        "about_heading": site.about_heading or "",
        "about_description": site.about_description or "",
        "about_image_path": site.about_image_path or "",
        "terms_html": site.terms_html or "",
        "privacy_html": site.privacy_html or "",
        "nurse_consent_terms_html": site.nurse_consent_terms_html or "",
    }
