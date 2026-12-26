"""Panel content service: hospital branches, About/Terms/Privacy pages,
site settings, audit-log viewer, consent verify/PDF, SOS actions.
Har mutation AdminAuditLog likhta hai (spec rule)."""
from fastapi import HTTPException, Request
from mongoengine import Q

from app.models.audit import AdminAuditLog
from app.models.nurse import NurseConsent
from app.models.settings import SiteSettings, get_site_settings
from app.models.user import HospitalModel, User
from app.services.audit_service import log_audit
from app.services.html_sanitize import sanitize_html

PAGE_KINDS = {"about": "about_html", "terms": "terms_html",
              "privacy": "privacy_html"}


def _clamp(page: int, page_size: int) -> tuple[int, int]:
    return max(page, 1), min(max(page_size, 1), 100)


# ---------------------------------------------------------------- hospital
def list_hospitals(q: str | None) -> list[dict]:
    base = HospitalModel.objects
    if q:
        base = base.filter(Q(name__icontains=q) | Q(phone__icontains=q))
    return [
        {
            "id": str(h.id), "name": h.name, "address": h.address or "—",
            "phone": h.phone or "—", "is_active": h.is_active,
            "created": h.created_at.strftime("%Y-%m-%d") if h.created_at else "",
        }
        for h in base.order_by("name")
    ]


def _hospital_or_404(hospital_id: str) -> HospitalModel:
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        h = HospitalModel.objects(id=ObjectId(hospital_id)).first()
    except (InvalidId, TypeError):
        h = None
    if h is None:
        raise HTTPException(status_code=404, detail="Hospital not found")
    return h


def create_hospital(admin: User, request: Request, form: dict) -> HospitalModel:
    name = str(form.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name is required")
    h = HospitalModel(
        name=name[:200],
        address=str(form.get("address") or "").strip()[:500],
        phone=str(form.get("phone") or "").strip()[:15],
        email=str(form.get("email") or "").strip()[:120],
    ).save()
    log_audit(request, admin, action="create", module="hospital",
              target_id=str(h.id), summary=f"Hospital '{h.name}' created")
    return h


def update_hospital(admin: User, request: Request, hospital_id: str,
                    form: dict) -> HospitalModel:
    h = _hospital_or_404(hospital_id)
    name = str(form.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name is required")
    h.name = name[:200]
    h.address = str(form.get("address") or "").strip()[:500]
    h.phone = str(form.get("phone") or "").strip()[:15]
    h.email = str(form.get("email") or "").strip()[:120]
    h.save()
    log_audit(request, admin, action="update", module="hospital",
              target_id=str(h.id), summary=f"Hospital '{h.name}' updated")
    return h


def toggle_hospital(admin: User, request: Request, hospital_id: str) -> HospitalModel:
    h = _hospital_or_404(hospital_id)
    h.is_active = not h.is_active
    h.save()
    log_audit(request, admin,
              action="activate" if h.is_active else "deactivate",
              module="hospital", target_id=str(h.id),
              summary=f"Hospital '{h.name}' -> is_active={h.is_active}")
    return h


# ---------------------------------------------------------------- pages
def save_pages(admin: User, request: Request, form: dict) -> SiteSettings:
    """About/Terms/ teeno ek form se — SAVE PAR SANITIZE (spec rule)."""
    site = get_site_settings()
    changed: list[str] = []
    for kind, field in PAGE_KINDS.items():
        raw = str(form.get(kind) or "")
        clean = sanitize_html(raw)
        if getattr(site, field) != clean:
            setattr(site, field, clean)
            changed.append(kind)
    if "nurse_consent_terms_html" in form:
        raw = str(form.get("nurse_consent_terms_html") or "")
        clean = sanitize_html(raw)
        if site.nurse_consent_terms_html != clean:
            site.nurse_consent_terms_html = clean
            changed.append("nurse_consent_terms")
    if "about_heading" in form:
        heading = str(form.get("about_heading") or "").strip()[:160]
        if site.about_heading != heading:
            site.about_heading = heading
            changed.append("about_heading")
    if "about_description" in form:
        description = str(form.get("about_description") or "").strip()[:3000]
        if site.about_description != description:
            site.about_description = description
            changed.append("about_description")
    image_path = _store_brand_logo(form.get("about_image"))
    if image_path:
        site.about_image_path = image_path
        changed.append("about_image")
    if changed:
        site.updated_at = site.updated_at  # touch
        from datetime import datetime, timezone

        site.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
        site.save()
        log_audit(request, admin, action="update", module="about",
                  target_id=str(site.id),
                  summary=f"Pages saved (sanitized): {', '.join(changed)}")
    return site


# ---------------------------------------------------------------- site settings
def _store_brand_logo(upload) -> str | None:
    """Validate and store an uploaded raster logo under the ignored uploads dir."""
    if upload is None or not getattr(upload, "filename", ""):
        return None
    from io import BytesIO
    from pathlib import Path
    from uuid import uuid4

    from fastapi import HTTPException
    from PIL import Image, UnidentifiedImageError

    content = upload.file.read(3 * 1024 * 1024 + 1)
    if not content:
        raise HTTPException(status_code=400, detail="Choose a logo image")
    if len(content) > 3 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Logo image must be 3 MB or smaller")
    try:
        image = Image.open(BytesIO(content))
        image.verify()
        image_format = image.format
    except (UnidentifiedImageError, OSError):
        raise HTTPException(status_code=400, detail="Logo must be a valid PNG, JPEG or WebP image")
    extensions = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}
    extension = extensions.get(image_format or "")
    if extension is None:
        raise HTTPException(status_code=400, detail="Logo must be a PNG, JPEG or WebP image")

    app_root = Path(__file__).resolve().parents[1]
    directory = app_root / "uploads" / "brand"
    directory.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid4().hex}.{extension}"
    (directory / filename).write_bytes(content)
    return f"/uploads/brand/{filename}"


def save_site_settings(admin: User, request: Request, form: dict) -> SiteSettings:
    site = get_site_settings()
    site.company_name = str(form.get("company_name") or site.company_name)[:200]
    site.company_address = str(form.get("company_address") or "")[:500]
    site.company_phone = str(form.get("company_phone") or "")[:15]
    site.company_email = str(form.get("company_email") or "")[:120]
    logo_path = _store_brand_logo(form.get("logo"))
    if logo_path:
        site.logo_path = logo_path
    from datetime import datetime, timezone

    site.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    site.save()
    log_audit(request, admin, action="update", module="settings",
              target_id=str(site.id),
              summary=f"Site settings: {site.company_name}"
                      + (" (logo updated)" if logo_path else ""))
    return site


# ---------------------------------------------------------------- audit viewer
def list_audit_logs(
    module: str | None, action: str | None, q: str | None,
    page: int, page_size: int,
) -> tuple[list[dict], int]:
    page, page_size = _clamp(page, page_size)
    base = AdminAuditLog.objects
    if module:
        base = base.filter(module=module)
    if action:
        base = base.filter(action=action)
    if q:
        users = User.objects.filter(Q(phone__icontains=q) | Q(name__icontains=q))
        base = base.filter(
            Q(summary__icontains=q) | Q(target_id__icontains=q)
            | Q(admin__in=list(users))
        )
    total = base.count()
    rows = [
        {
            "id": str(a.id),
            "when": a.created_at.strftime("%Y-%m-%d %H:%M") if a.created_at else "",
            "admin": f"{a.admin.name or ''} ({a.admin.phone})".strip(),
            "action": a.action, "module": a.module,
            "target": a.target_id or "—",
            "summary": a.summary or "", "ip": a.ip or "—",
        }
        for a in base.order_by("-created_at").skip((page - 1) * page_size)
        .limit(page_size)
    ]
    return rows, total


# ---------------------------------------------------------------- consent
def list_consents(
    status: str | None, q: str | None, page: int, page_size: int,
) -> tuple[list[dict], int]:
    page, page_size = _clamp(page, page_size)
    base = NurseConsent.objects
    if status == "verified":
        base = base.filter(admin_verified=True)
    elif status == "pending":
        base = base.filter(admin_verified=False)
    if q:
        users = User.objects.filter(Q(phone__icontains=q) | Q(name__icontains=q))
        base = base.filter(nurse__in=list(users))
        if status == "verified":
            base = base.filter(admin_verified=True)
        elif status == "pending":
            base = base.filter(admin_verified=False)
    total = base.count()
    rows = []
    for c in base.order_by("-created_at").skip((page - 1) * page_size).limit(page_size):
        rows.append(
            {
                "id": str(c.id),
                "nurse": f"{c.nurse.name or ''} ({c.nurse.phone})".strip(),
                "signed": c.signed_at.strftime("%Y-%m-%d") if c.signed_at else "—",
                "verified": c.admin_verified,
                "has_pdf": bool(c.pdf_path),
                "shift": c.shift_type or "—",
            }
        )
    return rows, total


def _consent_or_404(consent_id: str) -> NurseConsent:
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        c = NurseConsent.objects(id=ObjectId(consent_id)).first()
    except (InvalidId, TypeError):
        c = None
    if c is None:
        raise HTTPException(status_code=404, detail="Consent not found")
    return c


def verify_consent(admin: User, request: Request, consent_id: str,
                   verified: bool) -> NurseConsent:
    c = _consent_or_404(consent_id)
    if not c.signed_at and verified:
        raise HTTPException(status_code=400,
                            detail="Unsigned consent cannot be verified")
    c.admin_verified = verified
    c.save()
    log_audit(request, admin,
              action="verify" if verified else "unverify",
              module="consent", target_id=str(c.id),
              summary=f"Consent {c.nurse.phone} -> verified={verified}")
    return c


def consent_pdf_path(consent_id: str) -> str:
    """app/uploads ke under ka validated path — warna 404 (traversal guard).
    nurse_service pdf_path ko 'uploads/consents/...' store karta hai
    (app/ root-relative) — usi se join karte hain."""
    from pathlib import Path

    c = _consent_or_404(consent_id)
    if not c.pdf_path:
        raise HTTPException(status_code=404, detail="Consent PDF has not been generated")
    app_root = Path(__file__).resolve().parents[1]      # backend/app
    target = (app_root / c.pdf_path).resolve()
    uploads_root = (app_root / "uploads").resolve()
    if not str(target).startswith(str(uploads_root)) or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found in uploads/")
    return str(target)


# ---------------------------------------------------------------- sos
def list_sos(status: str | None, page: int, page_size: int) -> tuple[list[dict], int]:
    page, page_size = _clamp(page, page_size)
    from app.models.ops import SOSAlert

    base = SOSAlert.objects
    if status in ("OPEN", "ACKNOWLEDGED", "RESOLVED"):
        base = base.filter(status=status)
    total = base.count()
    rows = []
    for a in base.order_by("-created_at").skip((page - 1) * page_size).limit(page_size):
        rows.append(
            {
                "id": str(a.id),
                "when": a.created_at.strftime("%Y-%m-%d %H:%M") if a.created_at else "",
                "user": f"{a.user.name or ''} ({a.user.phone})".strip(),
                "patient": a.patient.name if a.patient else "—",
                "message": a.message or "—",
                "status": a.status,
                "map_url": _map_url(a.latitude, a.longitude),
                "note": a.resolution_note or "",
                "resolved_by": a.resolved_by.phone if a.resolved_by else "",
            }
        )
    return rows, total


def _map_url(lat, lon) -> str:
    if lat is None or lon is None:
        return ""
    return f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=17/{lat}/{lon}"


def sos_acknowledge(admin: User, request: Request, alert_id: str):
    from app.services import notification_service as nsvc

    result = nsvc.sos_acknowledge(alert_id)   # OPEN -> ACK (409 rules)
    log_audit(request, admin, action="acknowledge", module="sos",
              target_id=alert_id, summary="SOS acknowledged")
    return result


def sos_resolve(admin: User, request: Request, alert_id: str, note: str):
    from app.services import notification_service as nsvc

    note = (note or "").strip()
    if not note:
        raise HTTPException(status_code=400, detail="Resolution note is required")
    alert = nsvc._get_alert(alert_id)
    result = nsvc.sos_resolve(alert_id, admin)   # ACK -> RESOLVED (409 rules)
    alert.reload()
    alert.resolution_note = note[:500]
    alert.save()
    log_audit(request, admin, action="resolve", module="sos",
              target_id=alert_id, summary=f"Resolved: {note[:120]}")
    return result
