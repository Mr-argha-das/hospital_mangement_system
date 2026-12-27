"""Nurse business logic — signup, consent, duty check-in/out, visits,
location, advance-request. Routes sirf guards + shaping karte hain."""
from datetime import datetime, timezone

from fastapi import HTTPException
from mongoengine.errors import NotUniqueError

from app.core.security import hash_password
from app.models.nurse import (
    BankDetails,
    NurseConsent,
    NurseDuty,
    NurseLiveLocation,
    NurseProfile,
    NurseSalary,
    NurseVisit,
)
from app.models.user import Role, User
from app.schemas.nurse import (
    ConsentSign,
    NurseSelfSignup,
    NurseSelfSignupUpdate,
)
from app.services.access_service import (
    get_assigned_patient_or_404,
    get_nurse_profile_or_404,
    nurse_active_patient_ids,
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------- signup
def self_signup(payload: NurseSelfSignup) -> User:
    """Public multi-step signup: User + NurseProfile banata hai.
    Duplicate phone -> 409 (unique index + explicit check dono)."""
    if User.objects(phone=payload.phone).first() is not None:
        raise HTTPException(status_code=409, detail="Phone already registered")

    bank = BankDetails(**payload.bank.model_dump()) if payload.bank else None
    data = payload.model_dump(exclude={"phone", "password", "bank"})

    user = User(
        role=Role.NURSE,
        phone=payload.phone,
        name=payload.name,
        father_name=payload.father_name,
        email=payload.email,
        password_hash=hash_password(payload.password) if payload.password else None,
        is_active=True,
    )
    try:
        user.save()
    except NotUniqueError:
        raise HTTPException(status_code=409, detail="Phone already registered")

    NurseProfile(
        user=user,
        nurse_type=data.get("nurse_type"),
        gender=data.get("gender"),
        permanent_address=data.get("permanent_address"),
        alternative_address=data.get("alternative_address"),
        aadhaar_front=data.get("aadhaar_front"),
        aadhaar_back=data.get("aadhaar_back"),
        aadhaar_number=data.get("aadhaar_number"),
        qualification_docs=data.get("qualification_docs") or [],
        experience_docs=data.get("experience_docs") or [],
        medical_docs=data.get("medical_docs") or [],
        police_docs=data.get("police_docs") or [],
        profile_photo=data.get("profile_photo"),
        bank=bank,
        # verification_status PENDING, created_by ADMIN — model defaults
    ).save()
    return user


# NurseSelfSignupUpdate ke ye fields USER par jaate hain, baaki profile par
_USER_FIELDS = {"name", "father_name", "email"}


def update_self_signup(user: User, payload: NurseSelfSignupUpdate) -> NurseProfile:
    """Partial update. Admin-set fields schema mein hi nahi — kabhi change nahi honge."""
    profile = get_nurse_profile_or_404(user)
    fields = payload.model_dump(exclude_unset=True)

    user_fields = {k: fields.pop(k) for k in list(fields) if k in _USER_FIELDS}
    if "bank" in fields:
        bank_data = fields.pop("bank")
        profile.bank = BankDetails(**bank_data) if bank_data else None

    for key, value in fields.items():
        setattr(profile, key, value)
    profile.updated_at = utcnow()
    profile.save()

    if user_fields:
        for key, value in user_fields.items():
            setattr(user, key, value)
        user.save()
    return profile


# ---------------------------------------------------------------- consent
def consent_status(user: User) -> dict:
    consent = NurseConsent.objects(nurse=user).first()
    if consent is None:
        return {"exists": False, "signed": False, "admin_verified": False}
    return {
        "exists": True,
        "signed": consent.signed_at is not None,
        "admin_verified": bool(consent.admin_verified),
        "signed_at": consent.signed_at,
        "shift_type": consent.shift_type,
        "duty_hours": consent.duty_hours,
        "salary": consent.salary,
        "payment_mode": consent.payment_mode,
        "salary_date": consent.salary_date,
    }


def sign_consent(user: User, payload: ConsentSign) -> NurseConsent:
    """Consent sign + profile.digital_signature bhi bhar dete hain
    (admin PHASE 5 mein digital_signature_verify karega).
    PHASE 4 TODO: signed consent ki PDF yahan generate hogi."""
    from app.models.settings import get_site_settings

    profile = get_nurse_profile_or_404(user)
    current_terms = get_site_settings().nurse_consent_terms_html or ""
    if not current_terms.strip():
        raise HTTPException(
            status_code=409,
            detail="Nurse consent terms are not published yet. Contact the admin.",
        )
    consent = NurseConsent.objects(nurse=user).first()
    if consent is not None and consent.admin_verified:
        raise HTTPException(status_code=409, detail="Consent already verified by admin")

    if consent is None:
        consent = NurseConsent(nurse=user)
    consent.shift_type = payload.shift_type
    consent.duty_hours = payload.duty_hours
    consent.salary = payload.salary
    consent.payment_mode = payload.payment_mode
    consent.salary_date = payload.salary_date
    consent.accepted_terms = payload.accepted_terms
    consent.accepted_duty = payload.accepted_duty
    consent.accepted_payment = payload.accepted_payment
    consent.terms_html = current_terms
    consent.signature = payload.signature
    consent.signed_at = utcnow()
    consent.save()

    profile.digital_signature = payload.signature
    profile.updated_at = utcnow()
    profile.save()

    # PHASE 4: consent PDF — uploads/consents/ + sha256 (footer mein content hash)
    _generate_consent_pdf(consent)
    return consent


def _generate_consent_pdf(consent) -> None:
    """PDF fail ho to sign fail na ho — sirf log (file missing par GET re-generate)."""
    import hashlib
    from pathlib import Path

    from app.models.settings import get_site_settings
    from app.services.face_engine import ImageDecodeError, decode_image
    from app.services.pdf_service import build_consent_pdf

    sig_bytes = None
    if consent.signature and consent.signature.startswith("data:"):
        try:
            sig_bytes = decode_image(consent.signature)
        except (ImageDecodeError, ValueError):
            sig_bytes = None

    pdf_bytes = build_consent_pdf(
        consent,
        nurse_name=consent.nurse.name or consent.nurse.phone,
        company=get_site_settings(),
        signature_bytes=sig_bytes,
    )

    app_root = Path(__file__).resolve().parents[1]  # backend/app
    out_dir = app_root / "uploads" / "consents"
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        fname = f"{consent.nurse.id}_{int(utcnow().timestamp())}.pdf"
        path = out_dir / fname
        path.write_bytes(pdf_bytes)
        consent.pdf_path = f"uploads/consents/{fname}"
        consent.pdf_sha256 = hashlib.sha256(pdf_bytes).hexdigest()
        consent.save()
    except OSError:
        import logging

        logging.getLogger("wecare.consent").warning(
            "Consent PDF save failed", exc_info=True
        )


# ---------------------------------------------------------------- duty
def current_duty(user: User) -> NurseDuty | None:
    return (
        NurseDuty.objects(nurse=user, is_active=True)
        .order_by("-duty_start")
        .first()
    )


def duty_out(duty: NurseDuty | None) -> dict | None:
    if duty is None:
        return None
    return {
        "duty_id": str(duty.id),
        "patient_id": str(duty.patient.id),
        "patient_name": getattr(duty.patient, "name", None),
        "duty_type": duty.duty_type,
        "shift": duty.shift,
        "care_role": duty.care_role,
        "ward": duty.ward,
        "room_no": duty.room_no,
        "address": duty.address,
        "duty_start": duty.duty_start,
        "duty_end": duty.duty_end,
        "check_in": duty.check_in,
        "check_out": duty.check_out,
        "duration_days": duty.duration_days,
        "price_perday": duty.price_perday,
        "is_active": duty.is_active,
    }


def duty_status(user: User) -> dict:
    duty = current_duty(user)
    return {
        "has_active_duty": duty is not None,
        "checked_in": bool(duty is not None and duty.check_in and not duty.check_out),
        "check_in": duty.check_in if duty else None,
        "check_out": duty.check_out if duty else None,
        "duty_id": str(duty.id) if duty else None,
    }


def check_in(user: User) -> NurseDuty:
    """Gate: APPROVED verification + verified signature + active duty + no double check-in.
    Shared attendance_service se guzarta hai — face punch-in ke saath consistent."""
    from app.services.attendance_service import apply_check_in

    profile = get_nurse_profile_or_404(user)
    if profile.verification_status != "APPROVED":
        raise HTTPException(status_code=403, detail="Nurse verification is not approved yet")
    if not profile.digital_signature_verify:
        raise HTTPException(status_code=403, detail="Digital signature is not verified yet")

    duty = current_duty(user)
    if duty is None:
        raise HTTPException(status_code=400, detail="No active duty found")
    if duty.check_in is not None:
        raise HTTPException(status_code=409, detail="Already checked in for this duty")

    # duty.check_in + aaj ki attendance (method=MANUAL) — ek hi shared service
    apply_check_in(user, duty, method="MANUAL")
    return duty


def check_out(user: User) -> NurseDuty:
    """Shared attendance_service — face punch-out ke saath consistent."""
    from app.services.attendance_service import apply_check_out

    duty = current_duty(user)
    if duty is None:
        raise HTTPException(status_code=400, detail="No active duty found")
    if duty.check_in is None:
        raise HTTPException(status_code=400, detail="Check-in required before check-out")
    if duty.check_out is not None:
        raise HTTPException(status_code=409, detail="Already checked out for this duty")

    apply_check_out(user, duty, method="MANUAL")
    return duty


# ---------------------------------------------------------------- visits
def create_visit(user: User, patient_id: str, note: str | None) -> NurseVisit:
    patient = get_assigned_patient_or_404(user, patient_id)
    active = NurseVisit.objects(nurse=user, status="ACTIVE").first()
    if active is not None:
        raise HTTPException(
            status_code=409, detail="An active visit already exists — complete it first"
        )
    return NurseVisit(nurse=user, patient=patient, note=note).save()


def complete_visit(user: User, visit_id: str) -> NurseVisit:
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        visit = NurseVisit.objects(id=ObjectId(visit_id), nurse=user).first()
    except (InvalidId, TypeError):
        visit = None
    if visit is None:
        raise HTTPException(status_code=404, detail="Visit not found")
    if visit.status == "COMPLETED":
        raise HTTPException(status_code=409, detail="Visit already completed")
    visit.status = "COMPLETED"
    visit.completed_at = utcnow()
    visit.save()
    return visit


def visit_out(v: NurseVisit) -> dict:
    return {
        "id": str(v.id),
        "patient_id": str(v.patient.id),
        "patient_name": getattr(v.patient, "name", None),
        "status": v.status,
        "note": v.note,
        "started_at": v.started_at,
        "completed_at": v.completed_at,
    }


# ---------------------------------------------------------------- location / salary
def update_location(user: User, latitude: float, longitude: float, accuracy: float) -> dict:
    """Background location ping (Phase 3 rules):
    - sirf CHECKED-IN nurse ke ping chalte hain (check-out ke baad band) -> 403
    - accuracy > 1000m -> ignore (store nahi)
    - throttle: 1 write / 20 sec per nurse -> ignore
    Ek nurse = ek document (upsert)."""
    duty = current_duty(user)
    if duty is None or duty.check_in is None or duty.check_out is not None:
        raise HTTPException(
            status_code=403, detail="Location only runs after duty check-in"
        )

    from app.services.attendance_service import MAX_GPS_ACCURACY_METERS

    if accuracy > MAX_GPS_ACCURACY_METERS:
        return {"detail": "Ping ignored (accuracy too low)", "ignored": True}

    loc = NurseLiveLocation.objects(nurse=user).first()
    if (
        loc is not None
        and loc.updated_at is not None
        and (utcnow() - loc.updated_at).total_seconds() < 20
    ):
        # throttle: 20 second mein sirf 1 write
        return {"detail": "Ping throttled (20s window)", "ignored": True}

    if loc is None:
        loc = NurseLiveLocation(nurse=user, lat=latitude, lng=longitude, accuracy=accuracy)
    else:
        loc.lat = latitude
        loc.lng = longitude
        loc.accuracy = accuracy
    loc.updated_at = utcnow()
    loc.save()
    return {"detail": "Location updated", "ignored": False, "updated_at": loc.updated_at}


def salary_out(s: NurseSalary) -> dict:
    return {
        "id": str(s.id),
        "month": s.month,
        "base": s.base,
        "advance": s.advance,
        "deductions": s.deductions,
        "net": s.net,
        "status": s.status,
    }


def advance_request(user: User, amount: int) -> NurseSalary:
    """Advance request — logic `salary_service.request_advance` mein
    (ek hi PENDING at a time + net recompute). Amount INTEGER PAISE."""
    from app.services.salary_service import request_advance

    return request_advance(user, int(amount))
