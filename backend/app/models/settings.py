"""SiteSettings — singleton document: joining fee + company details (PDF headers)."""
from datetime import datetime, timezone

from mongoengine import DateTimeField, IntField, StringField
from app.models.import_fields import LegacyImport


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class SiteSettings(LegacyImport):
    """Ek hi document (lazy singleton). joining_fee_amount = INTEGER PAISE.
    Company details bill/payslip/consent PDF ke header mein jate hain.
    Admin edit Phase 5 mein."""

    joining_fee_amount = IntField(default=0)   # PAISE (env JOINING_FEE_AMOUNT_PAISE se seed)
    company_name = StringField(default="WeCare HMS")
    company_address = StringField(default="")
    company_phone = StringField(default="")
    company_email = StringField(default="")
    logo_path = StringField(default="")  # uploaded brand image path served by /uploads
    # Phase 5: About/Terms/Privacy HTML — save par sanitize (html_sanitize),
    # render autoescape+sanitized (app hi serve karta hai).
    about_html = StringField(default="")
    about_heading = StringField(default="")
    about_description = StringField(default="")
    about_image_path = StringField(default="")
    terms_html = StringField(default="")
    privacy_html = StringField(default="")
    nurse_consent_terms_html = StringField(
        default=(
            "<h2>Nurse Consent</h2>"
            "<p>I will perform the assigned work responsibly. I have read and "
            "understood the duty hours, salary and payment terms shown in the app.</p>"
        )
    )
    updated_at = DateTimeField(default=utcnow)

    meta = {"collection": "site_settings"}


def get_site_settings() -> SiteSettings:
    """Lazy singleton — pehli baar env defaults se banta hai."""
    from app.core.config import settings as cfg

    s = SiteSettings.objects.first()
    if s is None:
        s = SiteSettings(joining_fee_amount=cfg.JOINING_FEE_AMOUNT_PAISE).save()
    return s
