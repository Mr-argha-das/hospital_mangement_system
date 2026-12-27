"""Panel nurse operations — list/search/pagination, approvals, block, face
reset, duty assign. Reuse: access_service (mask/bank/404), audit_service.
Money: price form se ₹ aata hai, DB mein INTEGER PAISE."""
from datetime import timedelta

from fastapi import HTTPException, Request
from mongoengine import Q

from app.models.nurse import (
    CARE_ROLES,
    DUTY_TYPES,
    SHIFTS,
    NurseAttendance,
    NurseConsent,
    NurseDuty,
    NurseFaceTemplate,
    NurseProfile,
    utcnow,
)
from app.models.patient import PatientProfile
from app.models.user import User
from app.services.access_service import bank_out, mask_aadhaar
from app.services.audit_service import log_audit

PAGE_SIZE_DEFAULT = 25
PAGE_SIZE_MAX = 100


def _clamp(page: int, page_size: int) -> tuple[int, int]:
    page = max(page, 1)
    page_size = min(max(page_size, 1), PAGE_SIZE_MAX)
    return page, page_size


def get_nurse_or_404(nurse_id: str) -> tuple[User, NurseProfile]:
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        user = User.objects(id=ObjectId(nurse_id), role="NURSE").first()
    except (InvalidId, TypeError):
        user = None
    if user is None:
        raise HTTPException(status_code=404, detail="Nurse not found")
    profile = NurseProfile.objects(user=user).first()
    if profile is None:
        raise HTTPException(status_code=404, detail="Nurse profile not found")
    return user, profile


# ---------------------------------------------------------------- lists
def _row(profile: NurseProfile) -> dict:
    u = profile.user
    return {
        "id": str(u.id),
        "name": u.name or "",
        "phone": u.phone,
        "status": profile.verification_status,
        "police": profile.police_verification_status,
        "active": u.is_active,
        "created_at": profile.created_at,
    }


def _paginate(profiles, page: int, page_size: int) -> tuple[list[dict], int]:
    page, page_size = _clamp(page, page_size)
    total = profiles.count()
    rows = [_row(p) for p in profiles.skip((page - 1) * page_size).limit(page_size)]
    return rows, total


def _with_q(base, q: str | None):
    if not q:
        return base
    users = User.objects(
        Q(phone__icontains=q) | Q(name__icontains=q)
    )
    return base.filter(user__in=list(users))


def list_nurses(q: str | None, status: str | None, page: int, page_size: int):
    base = NurseProfile.objects
    if status in ("PENDING", "APPROVED", "REJECTED"):
        base = base.filter(verification_status=status)
    base = _with_q(base, q)
    return _paginate(base.order_by("-created_at"), page, page_size)


def list_pending(q: str | None, page: int, page_size: int):
    """Self-registered queue — sab PENDING signups."""
    base = _with_q(NurseProfile.objects(verification_status="PENDING"), q)
    return _paginate(base.order_by("-created_at"), page, page_size)


def list_blocked(q: str | None, page: int, page_size: int):
    users = User.objects(role="NURSE", is_active=False)
    if q:
        users = users.filter(Q(phone__icontains=q) | Q(name__icontains=q))
    ids = [u.id for u in users]
    base = NurseProfile.objects(user__in=ids)
    return _paginate(base.order_by("-created_at"), page, page_size)


def list_caretaker(q: str | None, page: int, page_size: int):
    """Caretakers = ACTIVE duty (CARETAKER/BABY_CARETAKER) YA nurse_type par
    caretaker role (admin se add kiye gaye — duty abhi nahi hai)."""
    duties = NurseDuty.objects(
        is_active=True, care_role__in=["CARETAKER", "BABY_CARETAKER"]
    )
    nurse_ids = [d.nurse.id for d in duties]
    cond = Q(nurse_type__in=["CARETAKER", "BABY_CARETAKER"])
    if nurse_ids:
        cond |= Q(user__in=nurse_ids)
    base = NurseProfile.objects(cond)
    base = _with_q(base, q)
    return _paginate(base.order_by("-created_at"), page, page_size)


# ---------------------------------------------------------------- create
def create_staff(
    admin: User,
    request: Request,
    form: dict,
    *,
    module: str,
    allowed_care_roles: list[str],
    default_care_role: str,
) -> dict:
    """Admin se naya staff: User(role=NURSE) + NurseProfile (self_signup jaisa).
    Dup phone -> 409. Password required for password-based sign-in.
    Care role existing NurseProfile.nurse_type field par store hota hai
    (koi naya DB field nahi). Admin-created -> verification APPROVED
    (self-signup approval queue ke liye nahi)."""
    from mongoengine import NotUniqueError

    from app.core.security import hash_password, normalize_phone

    name = str(form.get("name") or "").strip()
    phone = normalize_phone(str(form.get("phone") or ""))
    password = str(form.get("password") or "")
    care_role = str(form.get("care_role") or default_care_role).strip().upper()
    gender = str(form.get("gender") or "").strip().upper()

    if not name:
        raise HTTPException(status_code=400, detail="Name is required")
    if len(phone) != 10 or not phone.isdigit():
        raise HTTPException(status_code=400, detail="Phone must be 10 digits")
    if len(password) < 8:
        raise HTTPException(
            status_code=400,
            detail="Password is required and must be at least 8 characters",
        )
    if care_role not in allowed_care_roles:
        raise HTTPException(status_code=400, detail="Invalid care role")
    if gender and gender not in {"MALE", "FEMALE", "OTHER"}:
        raise HTTPException(status_code=400, detail="Choose a valid gender")
    if User.objects(phone=phone).count() > 0:
        raise HTTPException(status_code=409, detail="Phone already registered")

    user = User(
        role="NURSE",
        phone=phone,
        name=name,
        father_name=str(form.get("father_name") or "").strip()[:200] or None,
        password_hash=hash_password(password),
        is_active=True,
    )
    try:
        user.save()
    except NotUniqueError:
        raise HTTPException(status_code=409, detail="Phone already registered")

    NurseProfile(
        user=user,
        nurse_type=care_role,
        gender=str(form.get("gender") or "").strip()[:20] or None,
        permanent_address=str(form.get("permanent_address") or "").strip()[:500] or None,
        alternative_address=str(form.get("alternative_address") or "").strip()[:500] or None,
        verification_status="APPROVED",
        created_by="ADMIN",
    ).save()
    log_audit(
        request, admin, action="create", module=module,
        target_id=str(user.id),
        summary=f"Staff '{name}' ({phone}) care_role={care_role}",
    )
    return {"id": str(user.id), "phone": phone, "care_role": care_role}


# ---------------------------------------------------------------- profile edit
def update_nurse_profile(admin: User, request: Request, nurse_id: str, form: dict) -> dict:
    from mongoengine import NotUniqueError

    from app.core.security import hash_password, normalize_phone
    from app.models.nurse import CARE_ROLES

    user, profile = get_nurse_or_404(nurse_id)
    name = str(form.get("name") or "").strip()
    phone = normalize_phone(str(form.get("phone") or ""))
    new_password = str(form.get("new_password") or "")
    care_role = str(form.get("care_role") or profile.nurse_type or "NURSING").upper()
    if not name:
        raise HTTPException(status_code=400, detail="Name is required")
    if len(phone) != 10 or not phone.isdigit():
        raise HTTPException(status_code=400, detail="Phone must be 10 digits")
    if new_password and len(new_password) < 8:
        raise HTTPException(
            status_code=400,
            detail="New password must be at least 8 characters",
        )
    if care_role not in CARE_ROLES:
        raise HTTPException(status_code=400, detail="Invalid care role")
    gender = str(form.get("gender") or "").strip().upper() if "gender" in form else None
    if gender and gender not in {"MALE", "FEMALE", "OTHER"}:
        raise HTTPException(status_code=400, detail="Choose a valid gender")
    existing = User.objects(phone=phone).first()
    if existing is not None and existing.id != user.id:
        raise HTTPException(status_code=409, detail="Phone already registered")
    old_phone = user.phone
    user.name = name[:200]
    user.phone = phone
    if "father_name" in form:
        user.father_name = str(form.get("father_name") or "").strip()[:200] or None
    if new_password:
        user.password_hash = hash_password(new_password)
        user.bump_token_version()
    try:
        user.save()
    except NotUniqueError:
        raise HTTPException(status_code=409, detail="Phone already registered")
    profile.nurse_type = care_role
    if gender is not None:
        profile.gender = gender or None
    if "permanent_address" in form:
        profile.permanent_address = str(form.get("permanent_address") or "").strip()[:500] or None
    if "alternative_address" in form:
        profile.alternative_address = str(form.get("alternative_address") or "").strip()[:500] or None
    profile.updated_at = utcnow()
    profile.save()
    log_audit(
        request, admin, action="update", module="nurses",
        target_id=str(user.id),
        summary=(
            f"Nurse {old_phone} updated"
            + ("; password reset by admin" if new_password else "")
        ),
    )
    return {"detail": "Nurse profile updated"}


# ---------------------------------------------------------------- admin document management
def update_nurse_documents(admin: User, request: Request, nurse_id: str, form: dict) -> dict:
    user, profile = get_nurse_or_404(nurse_id)
    from app.services.document_service import store_private_nurse_document

    scalar_fields = ("profile_photo", "aadhaar_front", "aadhaar_back", "digital_signature")
    list_fields = ("qualification_docs", "experience_docs", "medical_docs", "police_docs")
    for field in scalar_fields:
        value = str(form.get(field) or "").strip() or None
        uploaded = store_private_nurse_document(form.get(f"{field}_upload"))
        setattr(profile, field, uploaded or value)
    for field in list_fields:
        values = [line.strip() for line in str(form.get(field) or "").splitlines() if line.strip()]
        uploaded = store_private_nurse_document(form.get(f"{field}_upload"))
        if uploaded:
            values.append(uploaded)
        setattr(profile, field, values)
    profile.updated_at = utcnow()
    profile.save()
    log_audit(request, admin, action="update_documents", module="nurses",
              target_id=str(user.id), summary=f"Nurse {user.phone} documents updated")
    return {"detail": "Nurse documents updated"}


# ---------------------------------------------------------------- actions
def approve(admin: User, request: Request, nurse_id: str, reason: str = "") -> dict:
    user, profile = get_nurse_or_404(nurse_id)
    if profile.verification_status == "APPROVED":
        raise HTTPException(status_code=409, detail="Already APPROVED")
    profile.verification_status = "APPROVED"
    profile.updated_at = utcnow()
    profile.save()
    log_audit(
        request, admin, action="approve", module="nurses",
        target_id=str(user.id),
        summary=f"{user.phone} approved" + (f" — {reason}" if reason else ""),
    )
    return {"detail": "Nurse approved", "verification_status": "APPROVED"}


def reject(admin: User, request: Request, nurse_id: str, reason: str) -> dict:
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise HTTPException(status_code=400, detail="Rejection reason is required")
    user, profile = get_nurse_or_404(nurse_id)
    if profile.verification_status == "REJECTED":
        raise HTTPException(status_code=409, detail="Already REJECTED")
    profile.verification_status = "REJECTED"
    profile.updated_at = utcnow()
    profile.save()
    log_audit(
        request, admin, action="reject", module="nurses",
        target_id=str(user.id), summary=f"{user.phone} rejected — {reason}",
    )
    return {"detail": "Nurse rejected", "verification_status": "REJECTED"}


def verify_police(admin: User, request: Request, nurse_id: str, status: str) -> dict:
    if status not in ("VERIFIED", "PENDING"):
        raise HTTPException(status_code=400, detail="Status must be VERIFIED or PENDING")
    user, profile = get_nurse_or_404(nurse_id)
    profile.police_verification_status = status
    profile.updated_at = utcnow()
    profile.save()
    log_audit(
        request, admin, action="verify_police", module="nurses",
        target_id=str(user.id), summary=f"{user.phone} police={status}",
    )
    return {"detail": f"Police verification {status}", "police_verification_status": status}


def verify_signature(admin: User, request: Request, nurse_id: str, value: bool) -> dict:
    user, profile = get_nurse_or_404(nurse_id)
    profile.digital_signature_verify = bool(value)
    profile.updated_at = utcnow()
    profile.save()
    log_audit(
        request, admin, action="verify_signature", module="nurses",
        target_id=str(user.id),
        summary=f"{user.phone} signature verified={bool(value)}",
    )
    return {"detail": "Signature updated", "digital_signature_verify": bool(value)}


def block(admin: User, request: Request, nurse_id: str) -> dict:
    """Soft-block: is_active=False + token_version bump (app token mar jata hai)."""
    user, _profile = get_nurse_or_404(nurse_id)
    if not user.is_active:
        raise HTTPException(status_code=409, detail="Already blocked")
    user.is_active = False
    user.bump_token_version()
    user.save()
    log_audit(
        request, admin, action="block", module="nurses",
        target_id=str(user.id), summary=f"{user.phone} blocked (tv bumped)",
    )
    return {"detail": "Nurse blocked", "is_active": False}


def unblock(admin: User, request: Request, nurse_id: str) -> dict:
    user, _profile = get_nurse_or_404(nurse_id)
    if user.is_active:
        raise HTTPException(status_code=409, detail="Already active")
    user.is_active = True
    user.save()
    log_audit(
        request, admin, action="unblock", module="nurses",
        target_id=str(user.id), summary=f"{user.phone} unblocked",
    )
    return {"detail": "Nurse unblocked", "is_active": True}


def reset_face(admin: User, request: Request, nurse_id: str) -> dict:
    """Face template DELETE (re-enrollment ke liye). Audit logged."""
    user, _profile = get_nurse_or_404(nurse_id)
    template = NurseFaceTemplate.objects(nurse=user).first()
    if template is None:
        raise HTTPException(status_code=404, detail="No face enrollment found")
    template.delete()
    log_audit(
        request, admin, action="face_reset", module="nurses",
        target_id=str(user.id), summary=f"{user.phone} face template deleted",
    )
    return {"detail": "Face enrollment reset — the nurse must re-enroll"}


def assign_duty(
    admin: User, request: Request, nurse_id: str, form: dict,
    module: str = "nurses",
) -> dict:
    """Duty assign: nurse + patient + shift + care_role + price (₹ -> PAISE).
    `module`: audit ka module (panel se patients page se bhi call hota hai)."""
    user, profile = get_nurse_or_404(nurse_id)

    patient_id = str(form.get("patient_id") or "").strip()
    if not patient_id:
        raise HTTPException(status_code=400, detail="Select a patient")
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        patient = PatientProfile.objects(id=ObjectId(patient_id)).first()
    except (InvalidId, TypeError):
        patient = None
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    if patient.is_archived:
        raise HTTPException(status_code=400, detail="Deleted patient cannot receive a new duty")
    if (patient.status or "OPEN") == "CLOSED":
        raise HTTPException(
            status_code=400,
            detail="Patient is closed — duty cannot be assigned",
        )

    shift = str(form.get("shift") or "")
    care_role = str(form.get("care_role") or "")
    duty_type = str(form.get("duty_type") or "10HR")
    if shift not in SHIFTS:
        raise HTTPException(status_code=400, detail="Invalid shift")
    if care_role not in CARE_ROLES:
        raise HTTPException(status_code=400, detail="Invalid care role")
    if duty_type not in DUTY_TYPES:
        raise HTTPException(status_code=400, detail="Invalid duty type")

    try:
        price_rupees = float(form.get("price_rupees") or 0)
    except (TypeError, ValueError):
        price_rupees = 0
    if price_rupees <= 0:
        raise HTTPException(status_code=400, detail="Price per day must be greater than 0")
    price_paise = int(round(price_rupees * 100))  # ₹ -> integer PAISE

    try:
        duration_days = int(form.get("duration_days") or 30)
    except (TypeError, ValueError):
        duration_days = 30

    start = utcnow()
    duty = NurseDuty(
        nurse=user,
        patient=patient,
        duty_type=duty_type,
        shift=shift,
        care_role=care_role,
        ward=str(form.get("ward") or "")[:50],
        room_no=str(form.get("room_no") or "")[:50],
        price_perday=price_paise,
        duration_days=duration_days,
        duty_start=start,
        duty_end=start + timedelta(days=duration_days),
        is_active=True,
    ).save()
    log_audit(
        request, admin, action="assign_duty", module=module,
        target_id=str(duty.id),
        summary=f"{user.phone} -> {patient.name} {shift}/{care_role} ₹{price_rupees}/day",
    )
    return {"detail": "Duty assigned", "duty_id": str(duty.id), "price_perday_paise": price_paise}


# ---------------------------------------------------------------- detail
def detail(nurse_id: str) -> dict:
    user, profile = get_nurse_or_404(nurse_id)
    duties = [
        {
            "id": str(d.id),
            "patient": d.patient.name if d.patient else "?",
            "shift": d.shift,
            "care_role": d.care_role,
            "price": d.price_perday,
            "active": d.is_active,
            "start": d.duty_start,
        }
        for d in NurseDuty.objects(nurse=user).order_by("-created_at").limit(20)
    ]
    consent = NurseConsent.objects(nurse=user).first()
    attendance_count = NurseAttendance.objects(nurse=user, punch_in_at__ne=None).count()

    docs: list[dict] = []

    def _add(label: str, field: str, value: str | None, idx: int | None = None):
        if value:
            docs.append({"label": label, "field": field, "idx": idx, "value": value})

    _add("Profile photo", "profile_photo", profile.profile_photo)
    _add("Aadhaar front", "aadhaar_front", profile.aadhaar_front)
    _add("Aadhaar back", "aadhaar_back", profile.aadhaar_back)
    _add("Digital signature", "digital_signature", profile.digital_signature)
    for i, v in enumerate(profile.qualification_docs or []):
        _add(f"Qualification {i + 1}", "qualification_docs", v, i)
    for i, v in enumerate(profile.experience_docs or []):
        _add(f"Experience {i + 1}", "experience_docs", v, i)
    for i, v in enumerate(profile.medical_docs or []):
        _add(f"Medical {i + 1}", "medical_docs", v, i)
    for i, v in enumerate(profile.police_docs or []):
        _add(f"Police {i + 1}", "police_docs", v, i)

    return {
        "user": user,
        "profile": profile,
        "aadhaar_masked": mask_aadhaar(profile.aadhaar_number),
        "bank": bank_out(profile.bank),
        "duties": duties,
        "consent_signed": bool(consent and consent.signed_at),
        "consent_verified": bool(consent and consent.admin_verified),
        "attendance_count": attendance_count,
        "docs": docs,
        "rows": None,
    }


# ---------------------------------------------------------------- document proxy
DOC_SCALAR_FIELDS = {"profile_photo", "aadhaar_front", "aadhaar_back", "digital_signature"}
DOC_LIST_FIELDS = {
    "qualification_docs", "experience_docs", "medical_docs", "police_docs",
}


def document_value(nurse_id: str, field: str, idx: int = 0) -> str:
    """Whitelisted field se document value (koi bhi arbitrary path nahi)."""
    _user, profile = get_nurse_or_404(nurse_id)
    if field in DOC_SCALAR_FIELDS:
        return getattr(profile, field, "") or ""
    if field in DOC_LIST_FIELDS:
        values = getattr(profile, field, []) or []
        if 0 <= idx < len(values):
            return values[idx]
        return ""
    raise HTTPException(status_code=400, detail="Unknown document field")
