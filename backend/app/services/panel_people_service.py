"""Panel people operations: patients, doctors, staff, relatives.
Rules: soft-delete (is_active flip, hard delete NAHI), audit every
create/update/activate/deactivate/assign/approve, phone sirf normalize_phone se."""
import re

from fastapi import HTTPException, Request
from mongoengine import NotUniqueError, Q

from app.core.security import hash_password, normalize_phone
from app.models.doctor import DoctorProfile, DoctorVisit
from app.models.patient import (
    PATIENT_STATUSES,
    PATIENT_STATUS_LABELS,
    RELATIVE_PERMISSIONS,
    PatientProfile,
    RelativeAccess,
    utcnow as patient_utcnow,
)
from app.models.staff import StaffProfile
from app.models.user import HospitalModel, Role, User
from app.services.audit_service import log_audit

PAGE_SIZE_DEFAULT = 25
PAGE_SIZE_MAX = 100


def _clamp(page: int, page_size: int) -> tuple[int, int]:
    return max(page, 1), min(max(page_size, 1), PAGE_SIZE_MAX)


def _page_args(page: int, page_size: int) -> tuple[int, int]:
    return _clamp(page, page_size)


def _phone(form: dict) -> str:
    phone = normalize_phone(str(form.get("phone") or ""))
    if not re.fullmatch(r"\d{10}", phone):
        raise HTTPException(status_code=400, detail="10-digit phone required")
    return phone


def _required(form: dict, field: str) -> str:
    value = str(form.get(field) or "").strip()
    if not value:
        raise HTTPException(status_code=400, detail=f"{field} is required")
    return value


def _set_password_if_provided(user: User, form: dict) -> None:
    """Set a password only when provided; never persist plaintext."""
    password = str(form.get("password") or "")
    if not password:
        return
    if len(password) < 8:
        raise HTTPException(
            status_code=400, detail="Password must be at least 8 characters"
        )
    user.password_hash = hash_password(password)
    user.bump_token_version()


def _user_or_404(user_id: str, role: str) -> User:
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        user = User.objects(id=ObjectId(user_id), role=role).first()
    except (InvalidId, TypeError):
        user = None
    if user is None:
        raise HTTPException(status_code=404, detail=f"{role} not found")
    return user


def _patient_profile_or_404(user_id: str) -> PatientProfile:
    """Panel URLs User id use karte hain -> PatientProfile."""
    user = _user_or_404(user_id, Role.PATIENT)
    profile = PatientProfile.objects(user=user).first()
    if profile is None:
        raise HTTPException(status_code=404, detail="Patient profile not found")
    return profile


def _float_or_none(value: str | None) -> float | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid number")


# ================================================================ patients
def _patient_base(
    q: str | None = None, status: str | None = None, archived: bool = False,
):
    """Patient search, lifecycle status, and separate reversible archive filter."""
    base = PatientProfile.objects
    if archived:
        base = base.filter(is_archived=True)
    else:
        # Legacy rows do not have is_archived and are treated as visible records.
        base = base.filter(Q(is_archived=False) | Q(is_archived__exists=False))
    if q:
        users = User.objects(role=Role.PATIENT).filter(
            Q(phone__icontains=q) | Q(name__icontains=q)
        )
        base = base.filter(user__in=list(users))
    if status:
        if status not in PATIENT_STATUSES:
            raise HTTPException(status_code=400, detail="Invalid status filter")
        # purane docs mein status field missing -> unhe OPEN maana jata hai
        if status == "OPEN":
            base = base.filter(Q(status="OPEN") | Q(status__exists=False))
        else:
            base = base.filter(status=status)
    return base


def list_patients(
    q: str | None, page: int, page_size: int, status: str | None = None,
    archived: bool = False,
) -> tuple[list[dict], int]:
    page, page_size = _page_args(page, page_size)
    base = _patient_base(q, status, archived=archived)
    total = base.count()
    from datetime import date as _date
    today = _date.today()
    rows = []
    for p in base.order_by("-created_at").skip((page - 1) * page_size).limit(page_size):
        u = p.user
        key = p.status or "OPEN"
        # service window (Data Import) — end date se DERIVED open/closed
        start_txt = (
            p.service_start.strftime("%Y-%m-%d") if p.service_start else "—"
        )
        if p.service_end:
            if p.service_end <= today:
                end_txt = f"{p.service_end.strftime('%Y-%m-%d')} → Closed"
            else:
                end_txt = f"{p.service_end.strftime('%Y-%m-%d')} → Active"
        else:
            end_txt = "— (no end date → Active)"
        rows.append(
            {
                "id": str(u.id),
                "name": p.name or u.name or "",
                "phone": u.phone,
                "age": p.age if p.age is not None else "—",
                "gender": p.gender or "—",
                "status": "Deleted" if p.is_archived else PATIENT_STATUS_LABELS.get(key, "Active"),
                "status_key": key,
                "is_archived": bool(p.is_archived),
                "service_start": start_txt,
                "service_end": end_txt,
                "created": p.created_at.strftime("%Y-%m-%d") if p.created_at else "",
            }
        )
    return rows, total


def patient_status_counts(q: str | None = None) -> dict:
    """Counts for visible lifecycle tabs plus the reversible archive view."""
    counts = {"all": _patient_base(q).count()}
    for key in PATIENT_STATUSES:
        counts[key] = _patient_base(q, key).count()
    counts["archived"] = _patient_base(q, archived=True).count()
    return counts


def create_patient(admin: User, request: Request, form: dict) -> dict:
    phone = _phone(form)
    name = _required(form, "name")
    if User.objects(phone=phone).first() is not None:
        raise HTTPException(status_code=409, detail="Phone already registered")
    try:
        user = User(role=Role.PATIENT, phone=phone, name=name, is_active=True)
        _set_password_if_provided(user, form)
        user.save()
        profile = PatientProfile(
            user=user, name=name,
            age=_float_or_none(form.get("age")),
            gender=str(form.get("gender") or "")[:20],
            address=str(form.get("address") or "")[:500],
            diagnosis=str(form.get("diagnosis") or "")[:1000],
            father_husband=str(form.get("father_husband") or "")[:200],
            relative_number=str(form.get("relative_number") or "")[:15],
            alternative_number=str(form.get("alternative_number") or "")[:15],
        ).save()
    except NotUniqueError:
        raise HTTPException(status_code=409, detail="Phone already registered")
    log_audit(request, admin, action="create", module="patients",
              target_id=str(user.id), summary=f"Patient {phone} created")
    return {
        "detail": "Patient created",
        "patient_id": str(profile.id),
        "user_id": str(user.id),
    }


def update_patient(admin: User, request: Request, patient_id: str, form: dict) -> dict:
    profile = _patient_profile_or_404(patient_id)
    name = _required(form, "name")
    profile.name = name
    profile.age = _float_or_none(form.get("age"))
    profile.gender = str(form.get("gender") or "")[:20]
    profile.address = str(form.get("address") or "")[:500]
    profile.diagnosis = str(form.get("diagnosis") or "")[:1000]
    profile.father_husband = str(form.get("father_husband") or "")[:200]
    profile.relative_number = str(form.get("relative_number") or "")[:15]
    profile.alternative_number = str(form.get("alternative_number") or "")[:15]
    profile.updated_at = patient_utcnow()
    profile.user.name = name
    _set_password_if_provided(profile.user, form)
    profile.save()
    profile.user.save()
    log_audit(request, admin, action="update", module="patients",
              target_id=str(profile.id), summary=f"Patient {profile.user.phone} updated")
    return {"detail": "Patient updated"}


def set_patient_status(admin: User, request: Request, patient_id: str, status: str) -> dict:
    """Tri-state status change (list row + detail se). BLOCKED = login off,
    OPEN/CLOSED = login on (user.is_active ke saath sync)."""
    status = (status or "").strip().upper()
    if status not in PATIENT_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid status")
    profile = _patient_profile_or_404(patient_id)
    profile.status = status
    profile.updated_at = patient_utcnow()
    profile.save()
    user = profile.user
    should_active = status != "BLOCKED" and not profile.is_archived
    if user.is_active != should_active:
        user.is_active = should_active
        user.save()
    log_audit(request, admin, action="status_change", module="patients",
              target_id=str(profile.id),
              summary=f"Patient {user.phone} status -> {status}")
    return {"detail": f"Patient status set to {PATIENT_STATUS_LABELS[status]}"}


def toggle_patient(admin: User, request: Request, patient_id: str) -> dict:
    """Reversible soft archive. The case lifecycle status is left untouched."""
    profile = _patient_profile_or_404(patient_id)
    user = profile.user
    profile.is_archived = not bool(profile.is_archived)
    profile.updated_at = patient_utcnow()
    user.is_active = not profile.is_archived and profile.status != "BLOCKED"
    profile.save()
    user.save()
    action = "archive" if profile.is_archived else "restore"
    log_audit(
        request, admin, action=action, module="patients",
        target_id=str(profile.id),
        summary=f"Patient {user.phone} {'deleted' if profile.is_archived else 'restored'}; case status remains {profile.status or 'OPEN'}",
    )
    return {
        "detail": f"Patient {'deleted' if profile.is_archived else 'restored'}",
        "is_active": user.is_active,
        "is_archived": profile.is_archived,
    }


def assign_doctor(admin: User, request: Request, patient_id: str, form: dict) -> dict:
    """Patient par ACTIVE DoctorVisit link (doctor ki 'my-patients')."""
    profile = _patient_profile_or_404(patient_id)
    if profile.is_archived:
        raise HTTPException(status_code=400, detail="Deleted patient cannot receive a doctor assignment")
    doctor_id = str(form.get("doctor_id") or "").strip()
    doctor = _user_or_404(doctor_id, Role.DOCTOR) if doctor_id else None
    if doctor is None:
        raise HTTPException(status_code=400, detail="Select a doctor")
    existing = DoctorVisit.objects(
        doctor=doctor, patient=profile, status="ACTIVE"
    ).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Doctor is already assigned")
    visit = DoctorVisit(doctor=doctor, patient=profile, status="ACTIVE").save()
    log_audit(request, admin, action="assign_doctor", module="patients",
              target_id=str(profile.id),
              summary=f"{profile.user.phone} -> Dr {doctor.phone}")
    return {"detail": "Doctor assigned", "visit_id": str(visit.id)}


# ================================================================ doctors
def _doctor_hospital(form: dict, *, allow_inactive: bool = False):
    hospital_id = str(form.get("hospital_id") or "").strip()
    if not hospital_id:
        return None
    return _hospital_lookup_or_400(hospital_id, allow_inactive=allow_inactive)


def _hospital_lookup_or_400(hospital_id: str, *, allow_inactive: bool = False) -> HospitalModel:
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        hospital = HospitalModel.objects(id=ObjectId(hospital_id)).first()
    except (InvalidId, TypeError):
        hospital = None
    if hospital is None or (not allow_inactive and not hospital.is_active):
        raise HTTPException(status_code=400, detail="Select an active hospital")
    return hospital


def list_doctors(q: str | None, page: int, page_size: int) -> tuple[list[dict], int]:
    page, page_size = _page_args(page, page_size)
    base = DoctorProfile.objects
    if q:
        from mongoengine import Q

        users = User.objects(role=Role.DOCTOR).filter(
            Q(phone__icontains=q) | Q(name__icontains=q)
        )
        base = base.filter(user__in=list(users))
    total = base.count()
    rows = []
    for d in base.order_by("-created_at").skip((page - 1) * page_size).limit(page_size):
        u = d.user
        rows.append(
            {
                "id": str(u.id),
                "name": u.name or "",
                "phone": u.phone,
                "specialization": d.specialization or "—",
                "hospital": u.hospital.name if u.hospital else "—",
                "status": "Active" if u.is_active else "Blocked",
                "created": d.created_at.strftime("%Y-%m-%d") if d.created_at else "",
            }
        )
    return rows, total


def create_doctor(admin: User, request: Request, form: dict) -> dict:
    phone = _phone(form)
    name = _required(form, "name")
    if User.objects(phone=phone).first() is not None:
        raise HTTPException(status_code=409, detail="Phone already registered")
    hospital = _doctor_hospital(form)
    try:
        user = User(role=Role.DOCTOR, phone=phone, name=name, is_active=True,
                    hospital=hospital).save()
        profile = DoctorProfile(
            user=user,
            specialization=str(form.get("specialization") or "")[:120],
            qualification=str(form.get("qualification") or "")[:120],
            experience=str(form.get("experience") or "")[:60],
        ).save()
    except NotUniqueError:
        raise HTTPException(status_code=409, detail="Phone already registered")
    log_audit(request, admin, action="create", module="doctors",
              target_id=str(user.id), summary=f"Doctor {phone} created")
    return {"detail": "Doctor created", "doctor_id": str(profile.id)}


def update_doctor(admin: User, request: Request, doctor_id: str, form: dict) -> dict:
    user = _user_or_404(doctor_id, Role.DOCTOR)
    profile = DoctorProfile.objects(user=user).first()
    if profile is None:
        raise HTTPException(status_code=404, detail="Doctor profile not found")
    name = _required(form, "name")
    user.name = name
    user.hospital = _doctor_hospital(form, allow_inactive=True)
    user.save()
    profile.specialization = str(form.get("specialization") or "")[:120]
    profile.qualification = str(form.get("qualification") or "")[:120]
    profile.experience = str(form.get("experience") or "")[:60]
    from app.models.doctor import utcnow as doc_utcnow

    profile.updated_at = doc_utcnow()
    profile.save()
    log_audit(request, admin, action="update", module="doctors",
              target_id=str(user.id), summary=f"Doctor {user.phone} updated")
    return {"detail": "Doctor updated"}


def toggle_doctor(admin: User, request: Request, doctor_id: str) -> dict:
    user = _user_or_404(doctor_id, Role.DOCTOR)
    user.is_active = not user.is_active
    user.save()
    action = "activate" if user.is_active else "deactivate"
    log_audit(request, admin, action=action, module="doctors",
              target_id=str(user.id),
              summary=f"Doctor {user.phone} {'active' if user.is_active else 'inactive'}")
    return {"detail": "Doctor updated", "is_active": user.is_active}


# ================================================================ staff
def list_staff(q: str | None, page: int, page_size: int) -> tuple[list[dict], int]:
    page, page_size = _page_args(page, page_size)
    base = StaffProfile.objects
    if q:
        from mongoengine import Q

        users = User.objects(role=Role.STAFF).filter(
            Q(phone__icontains=q) | Q(name__icontains=q)
        )
        base = base.filter(user__in=list(users))
    total = base.count()
    rows = []
    for s in base.order_by("-created_at").skip((page - 1) * page_size).limit(page_size):
        u = s.user
        rows.append(
            {
                "id": str(u.id),
                "name": u.name or "",
                "phone": u.phone,
                "designation": s.designation or "—",
                "department": s.department or "—",
                "status": "Active" if u.is_active else "Blocked",
                "created": s.created_at.strftime("%Y-%m-%d") if s.created_at else "",
            }
        )
    return rows, total


def create_staff(admin: User, request: Request, form: dict) -> dict:
    phone = _phone(form)
    name = _required(form, "name")
    if User.objects(phone=phone).first() is not None:
        raise HTTPException(status_code=409, detail="Phone already registered")
    try:
        user = User(role=Role.STAFF, phone=phone, name=name, is_active=True).save()
        profile = StaffProfile(
            user=user,
            designation=str(form.get("designation") or "")[:120],
            department=str(form.get("department") or "")[:120],
        ).save()
    except NotUniqueError:
        raise HTTPException(status_code=409, detail="Phone already registered")
    log_audit(request, admin, action="create", module="staff",
              target_id=str(user.id), summary=f"Staff {phone} created")
    return {"detail": "Staff created", "staff_id": str(profile.id)}


def update_staff(admin: User, request: Request, staff_id: str, form: dict) -> dict:
    user = _user_or_404(staff_id, Role.STAFF)
    profile = StaffProfile.objects(user=user).first()
    if profile is None:
        raise HTTPException(status_code=404, detail="Staff profile not found")
    name = _required(form, "name")
    user.name = name
    user.save()
    profile.designation = str(form.get("designation") or "")[:120]
    profile.department = str(form.get("department") or "")[:120]
    from app.models.staff import utcnow as staff_utcnow

    profile.updated_at = staff_utcnow()
    profile.save()
    log_audit(request, admin, action="update", module="staff",
              target_id=str(user.id), summary=f"Staff {user.phone} updated")
    return {"detail": "Staff updated"}


def toggle_staff(admin: User, request: Request, staff_id: str) -> dict:
    user = _user_or_404(staff_id, Role.STAFF)
    user.is_active = not user.is_active
    user.save()
    action = "activate" if user.is_active else "deactivate"
    log_audit(request, admin, action=action, module="staff",
              target_id=str(user.id),
              summary=f"Staff {user.phone} {'active' if user.is_active else 'inactive'}")
    return {"detail": "Staff updated", "is_active": user.is_active}


# ================================================================ relatives
def list_relative_accesses(
    status: str | None, page: int, page_size: int
) -> tuple[list[dict], int]:
    page, page_size = _page_args(page, page_size)
    base = RelativeAccess.objects
    if status in ("PENDING", "APPROVED"):
        base = base.filter(status=status)
    total = base.count()
    rows = []
    for a in base.order_by("-created_at").skip((page - 1) * page_size).limit(page_size):
        rows.append(
            {
                "id": str(a.id),
                "relative": f"{a.relative.name or ''} ({a.relative.phone})".strip(),
                "relative_id": str(a.relative.id),
                "patient": a.patient.name or a.patient.user.phone,
                "status": a.status,
                "permissions": ", ".join(a.permissions) or "—",
            }
        )
    return rows, total


def approve_relative_access(
    admin: User, request: Request, access_id: str, form: dict
) -> dict:
    """Approve + permission checkboxes set (subset of RELATIVE_PERMISSIONS).
    Kam se kam 1 checkbox; whitelist ke bahar koi key accept nahi."""
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        access = RelativeAccess.objects(id=ObjectId(access_id)).first()
    except (InvalidId, TypeError):
        access = None
    if access is None:
        raise HTTPException(status_code=404, detail="Access request not found")

    granted = [k for k in RELATIVE_PERMISSIONS if form.get(k)]
    if not granted:
        raise HTTPException(status_code=400, detail="Select at least 1 permission")

    access.permissions = granted
    access.status = "APPROVED"
    from app.models.patient import utcnow as pat_utcnow

    access.save()
    log_audit(request, admin, action="approve", module="relatives",
              target_id=str(access.id),
              summary=(
                  f"{access.relative.phone} -> {access.patient.name or access.patient.user.phone}"
                  f" perms={','.join(granted)}"
              ))
    return {"detail": "Access approved", "permissions": granted}


def create_relative_user(admin: User, request: Request, form: dict) -> dict:
    phone = _phone(form)
    name = _required(form, "name")
    if User.objects(phone=phone).first() is not None:
        raise HTTPException(status_code=409, detail="Phone already registered")
    try:
        user = User(role=Role.RELATIVE, phone=phone, name=name, is_active=True)
        _set_password_if_provided(user, form)
        user.save()
    except NotUniqueError:
        raise HTTPException(status_code=409, detail="Phone already registered")
    log_audit(request, admin, action="create", module="relatives",
              target_id=str(user.id), summary=f"Relative {phone} created")
    return {"detail": "Relative created", "user_id": str(user.id)}


def update_relative_user(admin: User, request: Request, user_id: str, form: dict) -> dict:
    user = _user_or_404(user_id, Role.RELATIVE)
    name = _required(form, "name")
    user.name = name
    _set_password_if_provided(user, form)
    user.save()
    log_audit(request, admin, action="update", module="relatives",
              target_id=str(user.id), summary=f"Relative {user.phone} updated")
    return {"detail": "Relative updated"}


def toggle_relative_user(admin: User, request: Request, user_id: str) -> dict:
    user = _user_or_404(user_id, Role.RELATIVE)
    user.is_active = not user.is_active
    user.save()
    action = "activate" if user.is_active else "deactivate"
    log_audit(request, admin, action=action, module="relatives",
              target_id=str(user.id),
              summary=f"Relative {user.phone} {'active' if user.is_active else 'inactive'}")
    return {"detail": "Relative updated", "is_active": user.is_active}


def list_relative_users(q: str | None) -> list[dict]:
    """Bounded (100) relative users list — page section ke liye."""
    users = User.objects(role=Role.RELATIVE).order_by("-created_at").limit(100)
    if q:
        from mongoengine import Q

        users = User.objects(role=Role.RELATIVE).filter(
            Q(phone__icontains=q) | Q(name__icontains=q)
        ).order_by("-created_at").limit(100)
    return [
        {
            "id": str(u.id),
            "name": u.name or "",
            "phone": u.phone,
            "status": "Active" if u.is_active else "Blocked",
        }
        for u in users
    ]
