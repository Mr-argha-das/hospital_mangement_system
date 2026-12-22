"""Panel ops service: complaints (status workflow, NO hard delete),
leads (CRUD + HARD delete), equipment (CRUD + status, no delete),
medicine (CRUD + HARD delete), notifications compose/history, visits.
Har mutation AdminAuditLog likhta hai."""
from calendar import monthrange
from datetime import date
from fractions import Fraction
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from fastapi import HTTPException, Request
from mongoengine import Q

from app.models.ops import Complaint, Medicine
from app.models.user import User
from app.services.audit_service import log_audit


def _clamp(page: int, page_size: int) -> tuple[int, int]:
    return max(page, 1), min(max(page_size, 1), 100)


def _oid_or_404(model, oid: str, detail: str):
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        doc = model.objects(id=ObjectId(oid)).first()
    except (InvalidId, TypeError):
        doc = None
    if doc is None:
        raise HTTPException(status_code=404, detail=detail)
    return doc


# ---------------------------------------------------------------- complaints
def list_complaints(
    status: str | None, q: str | None, page: int, page_size: int,
) -> tuple[list[dict], int]:
    page, page_size = _clamp(page, page_size)
    base = Complaint.objects
    if status:
        base = base.filter(status=status)
    if q:
        users = User.objects.filter(Q(phone__icontains=q) | Q(name__icontains=q))
        base = base.filter(Q(subject__icontains=q) | Q(filed_by__in=list(users)))
        if status:
            base = base.filter(status=status)
    total = base.count()
    rows = [
        {
            "id": str(c.id),
            "when": c.created_at.strftime("%Y-%m-%d %H:%M") if c.created_at else "",
            "filed_by": f"{c.filed_by.name or ''} ({c.filed_by.phone})".strip(),
            "subject": c.subject,
            "status": c.status,
        }
        for c in base.order_by("-created_at").skip((page - 1) * page_size)
        .limit(page_size)
    ]
    return rows, total


COMPLAINT_STATUSES = ("OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED")


def set_complaint_status(admin: User, request: Request, complaint_id: str,
                         status: str) -> Complaint:
    if status not in COMPLAINT_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid status")
    c = _oid_or_404(Complaint, complaint_id, "Complaint not found")
    old, c.status = c.status, status
    c.save()
    log_audit(request, admin, action="update", module="complaints",
              target_id=str(c.id),
              summary=f"{c.subject[:60]}: {old} -> {status}")
    return c


def update_complaint(admin: User, request: Request, complaint_id: str,
                     form: dict) -> Complaint:
    c = _oid_or_404(Complaint, complaint_id, "Complaint not found")
    subject = str(form.get("subject") or "").strip()
    if subject:
        c.subject = subject[:300]
    c.description = str(form.get("description") or "")[:4000]
    c.save()
    log_audit(request, admin, action="update", module="complaints",
              target_id=str(c.id), summary=f"Edited: {c.subject[:60]}")
    return c


# ---------------------------------------------------------------- leads
def list_leads(status: str | None, q: str | None, page: int,
               page_size: int) -> tuple[list[dict], int]:
    from app.models.ops import Lead

    page, page_size = _clamp(page, page_size)
    base = Lead.objects
    if status:
        base = base.filter(status=status)
    if q:
        base = base.filter(Q(name__icontains=q) | Q(phone__icontains=q))
        if status:
            base = base.filter(status=status)
    total = base.count()
    rows = [
        {
            "id": str(l.id),
            "name": l.name, "phone": l.phone or "—",
            "source": l.source or "—", "status": l.status,
            "notes": (l.notes or "")[:80],
        }
        for l in base.order_by("-created_at").skip((page - 1) * page_size)
        .limit(page_size)
    ]
    return rows, total


LEAD_STATUSES = ("NEW", "CONTACTED", "CONVERTED", "LOST")


def create_lead(admin: User, request: Request, form: dict):
    from app.models.ops import Lead

    name = str(form.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name is required")
    lead = Lead(
        name=name[:200],
        phone=str(form.get("phone") or "").strip()[:15],
        source=str(form.get("source") or "").strip()[:50],
        status=str(form.get("status") or "NEW"),
        notes=str(form.get("notes") or "")[:2000],
    ).save()
    log_audit(request, admin, action="create", module="leads",
              target_id=str(lead.id), summary=f"Lead '{lead.name}' created")
    return lead


def update_lead(admin: User, request: Request, lead_id: str, form: dict):
    from app.models.ops import Lead

    lead = _oid_or_404(Lead, lead_id, "Lead not found")
    name = str(form.get("name") or "").strip()
    if name:
        lead.name = name[:200]
    lead.phone = str(form.get("phone") or "").strip()[:15]
    lead.source = str(form.get("source") or "").strip()[:50]
    if str(form.get("status") or lead.status) in LEAD_STATUSES:
        lead.status = str(form.get("status") or lead.status)
    lead.notes = str(form.get("notes") or lead.notes or "")[:2000]
    lead.save()
    log_audit(request, admin, action="update", module="leads",
              target_id=str(lead.id), summary=f"Lead '{lead.name}' updated")
    return lead


def delete_lead(admin: User, request: Request, lead_id: str) -> None:
    """HARD DELETE — spec: sirf medicine/leads + audit."""
    from app.models.ops import Lead

    lead = _oid_or_404(Lead, lead_id, "Lead not found")
    name = lead.name
    lead.delete()
    log_audit(request, admin, action="delete", module="leads",
              target_id=lead_id, summary=f"Lead '{name}' deleted")


# ---------------------------------------------------------------- equipment
def list_equipment(status: str | None, q: str | None, page: int,
                   page_size: int) -> tuple[list[dict], int]:
    from app.models.ops import Equipment

    page, page_size = _clamp(page, page_size)
    base = Equipment.objects
    if status:
        base = base.filter(status=status)
    if q:
        base = base.filter(
            Q(name__icontains=q) | Q(asset_tag__icontains=q)
            | Q(category__icontains=q)
        )
        if status:
            base = base.filter(status=status)
    total = base.count()
    rows = [
        {
            "id": str(e.id),
            "name": e.name, "category": e.category or "—",
            "asset_tag": e.asset_tag or "—", "status": e.status,
            "location": e.location or "—",
        }
        for e in base.order_by("name").skip((page - 1) * page_size)
        .limit(page_size)
    ]
    return rows, total


EQUIPMENT_STATUSES = ("AVAILABLE", "IN_USE", "MAINTENANCE", "RETIRED")


def create_equipment(admin: User, request: Request, form: dict):
    from app.models.ops import Equipment

    name = str(form.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name is required")
    e = Equipment(
        name=name[:200],
        category=str(form.get("category") or "").strip()[:80],
        asset_tag=str(form.get("asset_tag") or "").strip()[:50],
        status=str(form.get("status") or "AVAILABLE"),
        location=str(form.get("location") or "").strip()[:200],
    ).save()
    log_audit(request, admin, action="create", module="equipment",
              target_id=str(e.id), summary=f"Equipment '{e.name}' created")
    return e


def update_equipment(admin: User, request: Request, equipment_id: str, form: dict):
    from app.models.ops import Equipment

    e = _oid_or_404(Equipment, equipment_id, "Equipment not found")
    name = str(form.get("name") or "").strip()
    if name:
        e.name = name[:200]
    e.category = str(form.get("category") or e.category or "")[:80]
    e.asset_tag = str(form.get("asset_tag") or e.asset_tag or "")[:50]
    if str(form.get("status") or e.status) in EQUIPMENT_STATUSES:
        e.status = str(form.get("status") or e.status)
    e.location = str(form.get("location") or e.location or "")[:200]
    e.save()
    log_audit(request, admin, action="update", module="equipment",
              target_id=str(e.id), summary=f"Equipment '{e.name}' updated")
    return e


# ---------------------------------------------------------------- medicine
def list_medicines(q: str | None, page: int, page_size: int,
                   active_only: bool = True) -> tuple[list[dict], int]:
    page, page_size = _clamp(page, page_size)
    base = Medicine.objects
    if active_only:
        base = base.filter(is_active=True)
    if q:
        base = base.filter(
            Q(name__icontains=q) | Q(generic_name__icontains=q)
            | Q(manufacturer__icontains=q)
        )
        if active_only:
            base = base.filter(is_active=True)
    total = base.count()
    rows = [
        {
            "id": str(m.id),
            "name": m.name, "generic": m.generic_name or "—",
            "form": m.form or "—", "strength": m.strength or "—",
            "manufacturer": m.manufacturer or "—", "is_active": m.is_active,
        }
        for m in base.order_by("name").skip((page - 1) * page_size)
        .limit(page_size)
    ]
    return rows, total


def create_medicine(admin: User, request: Request, form: dict) -> Medicine:
    name = str(form.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name is required")
    m = Medicine(
        name=name[:200],
        generic_name=str(form.get("generic_name") or "").strip()[:200],
        form=str(form.get("form") or "").strip()[:50],
        strength=str(form.get("strength") or "").strip()[:50],
        manufacturer=str(form.get("manufacturer") or "").strip()[:200],
    ).save()
    log_audit(request, admin, action="create", module="medicine",
              target_id=str(m.id), summary=f"Medicine '{m.name}' created")
    return m


def update_medicine(admin: User, request: Request, medicine_id: str,
                    form: dict) -> Medicine:
    m = _oid_or_404(Medicine, medicine_id, "Medicine not found")
    name = str(form.get("name") or "").strip()
    if name:
        m.name = name[:200]
    m.generic_name = str(form.get("generic_name") or m.generic_name or "")[:200]
    m.form = str(form.get("form") or m.form or "")[:50]
    m.strength = str(form.get("strength") or m.strength or "")[:50]
    m.manufacturer = str(form.get("manufacturer") or m.manufacturer or "")[:200]
    m.save()
    log_audit(request, admin, action="update", module="medicine",
              target_id=str(m.id), summary=f"Medicine '{m.name}' updated")
    return m


def delete_medicine(admin: User, request: Request, medicine_id: str) -> None:
    """HARD DELETE — spec: sirf medicine/leads + audit."""
    m = _oid_or_404(Medicine, medicine_id, "Medicine not found")
    name = m.name
    m.delete()
    log_audit(request, admin, action="delete", module="medicine",
              target_id=medicine_id, summary=f"Medicine '{name}' deleted")


# ---------------------------------------------------------------- notifications
def compose_broadcast(admin: User, request: Request, form: dict) -> dict:
    """Form -> BroadcastIn -> notification_service.broadcast (FCM batches).
    Target: role select, ya user phone, ya sabhi active users."""
    from app.schemas.notification import BroadcastIn
    from app.services import notification_service as nsvc

    title = str(form.get("title") or "").strip()
    body = str(form.get("body") or "").strip()
    if not title or not body:
        raise HTTPException(status_code=400, detail="Title and body are required")

    # Target: all (default) | role (single select) | user (phone)
    target = str(form.get("target") or "all")
    roles: list[str] | None = None
    user_ids: list[str] | None = None
    if target == "role":
        role = str(form.get("role") or "").strip()
        if role not in ("NURSE", "DOCTOR", "PATIENT", "RELATIVE", "STAFF"):
            raise HTTPException(status_code=400, detail="Select a role")
        roles = [role]
    elif target == "user":
        phone = str(form.get("phone") or "").strip()
        found = User.objects(phone=phone).first() if phone else None
        if found is None:
            raise HTTPException(status_code=404, detail="User not found")
        user_ids = [str(found.id)]

    payload = BroadcastIn(title=title[:200], body=body[:1000],
                          roles=roles, user_ids=user_ids)
    result = nsvc.broadcast(payload)
    log_audit(request, admin, action="broadcast", module="notifications",
              summary=f"'{title[:60]}' -> {result.get('targets', 0)} users")
    return result


def list_notifications(page: int, page_size: int) -> tuple[list[dict], int]:
    from app.models.ops import Notification

    page, page_size = _clamp(page, page_size)
    base = Notification.objects
    total = base.count()
    rows = [
        {
            "id": str(n.id),
            "when": n.created_at.strftime("%Y-%m-%d %H:%M") if n.created_at else "",
            "user": f"{n.user.name or ''} ({n.user.phone})".strip(),
            "title": n.title, "body": (n.body or "")[:100],
        }
        for n in base.order_by("-created_at").skip((page - 1) * page_size)
        .limit(page_size)
    ]
    return rows, total


# ---------------------------------------------------------------- visits
def list_visits(status: str | None, q: str | None, page: int,
                page_size: int) -> tuple[list[dict], int]:
    from app.models.doctor import DoctorVisit

    page, page_size = _clamp(page, page_size)
    base = DoctorVisit.objects
    if status in ("ACTIVE", "COMPLETED"):
        base = base.filter(status=status)
    if q:
        users = User.objects.filter(Q(phone__icontains=q) | Q(name__icontains=q))
        base = base.filter(Q(doctor__in=list(users)) | Q(patient__in=_patient_profiles(users)))
        if status in ("ACTIVE", "COMPLETED"):
            base = base.filter(status=status)
    total = base.count()
    rows = [
        {
            "id": str(v.id),
            "started": v.started_at.strftime("%Y-%m-%d %H:%M") if v.started_at else "",
            "doctor": f"{v.doctor.name or ''} ({v.doctor.phone})".strip(),
            "patient": v.patient.name or v.patient.user.phone,
            "status": v.status,
        }
        for v in base.order_by("-started_at").skip((page - 1) * page_size)
        .limit(page_size)
    ]
    return rows, total


def _patient_profiles(users) -> list:
    from app.models.patient import PatientProfile

    return list(PatientProfile.objects(user__in=list(users)))


def complete_visit(admin: User, request: Request, visit_id: str):
    from app.models.doctor import DoctorVisit
    from app.services.nurse_service import utcnow

    v = _oid_or_404(DoctorVisit, visit_id, "Visit not found")
    if v.status == "COMPLETED":
        raise HTTPException(status_code=409, detail="Visit already completed")
    v.status = "COMPLETED"
    v.completed_at = utcnow()
    v.save()
    log_audit(request, admin, action="complete", module="visits",
              target_id=str(v.id),
              summary=f"{v.doctor.phone} -> {v.patient.name or v.patient.user.phone}")
    return v


# ---------------------------------------------------------------- equipment assignments

def equipment_total_paise(rate_paise: int, start: date, end: date, basis: str) -> int:
    """Inclusive rental total; monthly rates prorate each partial calendar month."""
    if end < start:
        raise ValueError("end date must be on or after start date")
    rate_paise = int(rate_paise)
    basis = basis.upper()
    if basis == "DAY":
        return rate_paise * ((end - start).days + 1)
    if basis != "MONTH":
        raise ValueError("billing basis must be DAY or MONTH")

    total = Fraction(0, 1)
    cursor = start
    while cursor <= end:
        month_days = monthrange(cursor.year, cursor.month)[1]
        days_in_period = min(end, date(cursor.year, cursor.month, month_days))
        active_days = (days_in_period - cursor).days + 1
        total += Fraction(rate_paise * active_days, month_days)
        cursor = date(cursor.year + (cursor.month == 12), (cursor.month % 12) + 1, 1)
    # Round once, half-up, to the nearest paise.
    return (2 * total.numerator + total.denominator) // (2 * total.denominator)


def _date_from_form(value: str | None, label: str) -> date:
    try:
        return date.fromisoformat(str(value or "").strip())
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{label} must be a valid date")


def _rupees_to_paise(value: str | None) -> int:
    try:
        amount = Decimal(str(value or "").strip()).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise HTTPException(status_code=400, detail="Enter a valid equipment rate")
    if not amount.is_finite() or amount < 0:
        raise HTTPException(status_code=400, detail="Equipment rate cannot be negative")
    return int(amount * 100)


def equipment_assignment_page_data(patient_id: str | None = None) -> dict:
    from bson import ObjectId
    from bson.errors import InvalidId
    from mongoengine import Q

    from app.models.nurse import utcnow as nurse_utcnow
    from app.models.ops import Equipment, EquipmentAssignment
    from app.models.patient import PatientProfile

    today = nurse_utcnow().date()
    patients = list(
        PatientProfile.objects(
            (Q(status="OPEN") | Q(status__exists=False))
            & (Q(is_archived=False) | Q(is_archived__exists=False))
        ).order_by("name").limit(500)
    )
    filter_patients = list(PatientProfile.objects.order_by("name").limit(500))
    selected_patient = None
    if patient_id:
        try:
            selected_patient = PatientProfile.objects(id=ObjectId(patient_id)).first()
        except (InvalidId, TypeError):
            selected_patient = None
        if selected_patient is None:
            raise HTTPException(status_code=404, detail="Patient not found")

    assignments = EquipmentAssignment.objects()
    if selected_patient:
        assignments = assignments.filter(patient=selected_patient)
    rows = []
    for assignment in assignments.order_by("-assigned_at").limit(300):
        rows.append({
            "id": str(assignment.id),
            "equipment_id": str(assignment.equipment.id),
            "equipment": assignment.equipment.name,
            "asset_tag": assignment.equipment.asset_tag or "—",
            "patient_id": str(assignment.patient.id),
            "patient": assignment.patient.name or assignment.patient.user.phone,
            "assigned_at": assignment.assigned_at,
            "returned_at": assignment.returned_at,
            "active": assignment.returned_at is None,
            "patient_status": assignment.patient.status or "OPEN",
            "rate": (int(assignment.rate_paise or 0) / 100),
            "billing_basis": assignment.billing_basis or "DAY",
            "start_date": assignment.start_date,
            "end_date": assignment.end_date,
            "total_amount": (int(assignment.total_amount_paise or 0) / 100),
        })

    return {
        "rows": rows,
        "patients": patients,
        "filter_patients": filter_patients,
        "selected_patient": selected_patient,
        "available_equipment": list(
            Equipment.objects(status="AVAILABLE").order_by("name").limit(500)
        ),
        "today": today,
    }


def assign_equipment(admin: User, request: Request, form: dict) -> dict:
    from bson import ObjectId
    from bson.errors import InvalidId

    from app.models.nurse import utcnow as nurse_utcnow
    from app.models.ops import Equipment, EquipmentAssignment
    from app.models.patient import PatientProfile

    try:
        equipment = Equipment.objects(id=ObjectId(str(form.get("equipment_id") or ""))).first()
        patient = PatientProfile.objects(id=ObjectId(str(form.get("patient_id") or ""))).first()
    except (InvalidId, TypeError):
        equipment = patient = None
    if equipment is None:
        raise HTTPException(status_code=404, detail="Equipment not found")
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    if patient.is_archived:
        raise HTTPException(status_code=400, detail="Archived patients cannot receive equipment assignments")
    if (patient.status or "OPEN") != "OPEN":
        raise HTTPException(status_code=400, detail="Equipment can only be assigned to an active patient")
    basis = str(form.get("billing_basis") or "").strip().upper()
    if basis not in ("DAY", "MONTH"):
        raise HTTPException(status_code=400, detail="Choose daily or monthly billing")
    rate_paise = _rupees_to_paise(form.get("rate"))
    start_date = _date_from_form(form.get("start_date"), "Start date")
    end_date = _date_from_form(form.get("end_date"), "End date")
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="End date must be on or after start date")
    total_amount = equipment_total_paise(rate_paise, start_date, end_date, basis)
    if equipment.status != "AVAILABLE":
        raise HTTPException(status_code=409, detail="Equipment is not available")
    active = EquipmentAssignment.objects(equipment=equipment, returned_at=None).first()
    if active is not None:
        raise HTTPException(status_code=409, detail="Equipment already has an active assignment")

    assignment = EquipmentAssignment(
        equipment=equipment,
        patient=patient,
        assigned_at=nurse_utcnow(),
        assigned_by=admin,
        rate_paise=rate_paise,
        billing_basis=basis,
        start_date=start_date,
        end_date=end_date,
        total_amount_paise=total_amount,
    ).save()
    equipment.status = "IN_USE"
    equipment.save()
    log_audit(
        request, admin, action="assign", module="equipment",
        target_id=str(assignment.id),
        summary=(
            f"Equipment {equipment.asset_tag or equipment.name} assigned to patient {patient.user.phone}; "
            f"rate={rate_paise} paise/{basis.lower()}, total={total_amount} paise, "
            f"period={start_date.isoformat()}..{end_date.isoformat()}"
        ),
    )
    return {"detail": "Equipment assigned", "assignment_id": str(assignment.id)}


def return_equipment(admin: User, request: Request, assignment_id: str) -> dict:
    from bson import ObjectId
    from bson.errors import InvalidId

    from app.models.nurse import utcnow as nurse_utcnow
    from app.models.ops import EquipmentAssignment

    try:
        assignment = EquipmentAssignment.objects(id=ObjectId(assignment_id)).first()
    except (InvalidId, TypeError):
        assignment = None
    if assignment is None:
        raise HTTPException(status_code=404, detail="Equipment assignment not found")
    if assignment.returned_at is not None:
        raise HTTPException(status_code=409, detail="Equipment was already returned")
    assignment.returned_at = nurse_utcnow()
    assignment.returned_by = admin
    assignment.save()
    assignment.equipment.status = "AVAILABLE"
    assignment.equipment.save()
    log_audit(
        request, admin, action="return", module="equipment",
        target_id=str(assignment.id),
        summary=f"Equipment {assignment.equipment.asset_tag or assignment.equipment.name} returned by patient {assignment.patient.user.phone}",
    )
    return {"detail": "Equipment returned"}


def equipment_assignments_for_patient(patient) -> list[dict]:
    from app.models.ops import EquipmentAssignment

    return [
        {
            "equipment": a.equipment.name,
            "asset_tag": a.equipment.asset_tag or "—",
            "assigned_at": a.assigned_at,
            "returned_at": a.returned_at,
            "status": "Assigned" if a.returned_at is None else "Returned",
            "rate": int(a.rate_paise or 0) / 100,
            "billing_basis": a.billing_basis or "DAY",
            "start_date": a.start_date,
            "end_date": a.end_date,
            "total_amount": int(a.total_amount_paise or 0) / 100,
        }
        for a in EquipmentAssignment.objects(patient=patient).order_by("-assigned_at")
    ]
