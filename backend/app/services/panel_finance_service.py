"""Panel finance: salary rows, bills list, payment history filters,
joining-fee setting, admin PDF downloads. Business logic Phase-4 services
(salary_service/billing_service/pdf_service) reuse hoti hai — yahan sirf
read queries + form→payload mapping. Money: DB/API PAISE, UI cells ₹ mein."""
from datetime import datetime, timezone

from fastapi import HTTPException, Request

from app.models.money import AllPaymentsHistory, PatientBill
from app.models.nurse import NurseSalary
from app.models.settings import SiteSettings, get_site_settings
from app.models.user import User
from app.schemas.billing import BillGenerate, BillItemIn, BillMarkPaid
from app.services import billing_service, pdf_service, salary_service
from app.services.audit_service import log_audit

PAGE_SIZE_DEFAULT = 25
PAGE_SIZE_MAX = 100


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _clamp(page: int, page_size: int) -> tuple[int, int]:
    return max(page, 1), min(max(page_size, 1), PAGE_SIZE_MAX)


def valid_month(month: str | None) -> str:
    if not month:
        return utcnow().strftime("%Y-%m")
    try:
        year, mon = map(int, month.split("-"))
        if not (2000 <= year <= 2100 and 1 <= mon <= 12):
            raise ValueError
        return f"{year:04d}-{mon:02d}"
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="Month must be YYYY-MM")


# ---------------------------------------------------------------- salary
def salary_rows(month: str) -> list[dict]:
    rows = []
    for s in NurseSalary.objects(month=month).order_by("created_at"):
        nurse = s.nurse
        rows.append(
            {
                "id": str(s.id),
                "nurse_id": str(nurse.id),
                "nurse": f"{nurse.name or ''} ({nurse.phone})".strip(),
                "present_days": salary_service.present_days_for(nurse, month),
                "pay_basis": salary_service.salary_basis(nurse)["kind"],
                "base": (s.base or 0) / 100,
                "advance": (s.advance or 0) / 100,
                "deductions": (s.deductions or 0) / 100,
                "bonus": (s.bonus or 0) / 100,
                "net": (s.net or 0) / 100,
                "status": s.status,
                "mode": s.payment_mode or "—",
                "reference": s.payment_reference or "—",
                "advance_pending": s.status == "PENDING" and (s.advance or 0) > 0,
            }
        )
    return rows


def admin_payslip_pdf(nurse_id: str, month: str) -> bytes:
    """Admin payslip download — wahi reportlab builder (Phase-4)."""
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        nurse = User.objects(id=ObjectId(nurse_id), role="NURSE").first()
    except (InvalidId, TypeError):
        nurse = None
    if nurse is None:
        raise HTTPException(status_code=404, detail="Nurse not found")
    salary = NurseSalary.objects(nurse=nurse, month=month).first()
    if salary is None:
        raise HTTPException(status_code=404, detail="No salary record for this month")
    present = salary_service.present_days_for(nurse, month)
    return pdf_service.build_payslip_pdf(
        salary,
        nurse_name=nurse.name or nurse.phone,
        present_days=present,
        company=get_site_settings(),
    )


# ---------------------------------------------------------------- bills
def bill_payload_from_form(form: dict) -> BillGenerate:
    """Form (₹ inputs) -> BillGenerate (PAISE). Up to 3 item rows; mode=duty."""
    patient_id = str(form.get("patient_id") or "").strip()
    if not patient_id:
        raise HTTPException(status_code=400, detail="Select a patient")
    period_from = str(form.get("period_from") or "").strip()
    period_to = str(form.get("period_to") or "").strip()
    if not period_from or not period_to:
        raise HTTPException(status_code=400, detail="Period is required")

    def _rupees_to_paise(value: str | None) -> int:
        value = (value or "").strip()
        if not value:
            return 0
        try:
            return int(round(float(value) * 100))
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid amount")

    items: list[BillItemIn] = []
    for i in (1, 2, 3):
        desc = str(form.get(f"item{i}_desc") or "").strip()
        qty = str(form.get(f"item{i}_qty") or "").strip()
        rate = str(form.get(f"item{i}_rate") or "").strip()
        if desc and qty and rate:
            try:
                items.append(
                    BillItemIn(
                        description=desc, qty=float(qty),
                        rate=_rupees_to_paise(rate),
                    )
                )
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid quantity")

    from_duty = str(form.get("mode") or "items") == "duty"
    if not from_duty and not items:
        raise HTTPException(status_code=400, detail="At least 1 item or duty mode is required")

    return BillGenerate(
        patient_id=patient_id,
        period_from=period_from,
        period_to=period_to,
        items=items or None,
        from_duty=from_duty,
        discount=_rupees_to_paise(form.get("discount")),
        tax=_rupees_to_paise(form.get("tax")),
    )


def list_bills(
    status: str | None, q: str | None, page: int, page_size: int
) -> tuple[list[dict], int]:
    page, page_size = _clamp(page, page_size)
    base = PatientBill.objects
    if status in ("DRAFT", "UNPAID", "PAID"):
        base = base.filter(status=status)
    if q:
        from mongoengine import Q

        from app.models.patient import PatientProfile

        # bill_no ya patient (name/phone) se search
        users = User.objects.filter(
            Q(phone__icontains=q) | Q(name__icontains=q)
        )
        profiles = list(PatientProfile.objects(user__in=list(users)))
        base = base.filter(Q(bill_no__icontains=q) | Q(patient__in=profiles))
        if status in ("DRAFT", "UNPAID", "PAID"):
            base = base.filter(status=status)
    total = base.count()
    rows = []
    for b in base.order_by("-created_at").skip((page - 1) * page_size).limit(page_size):
        rows.append(
            {
                "id": str(b.id),
                "bill_no": b.bill_no,
                "patient": b.patient.name or b.patient.user.phone,
                "total": (b.total or 0) / 100,
                "status": b.status,
                "created": b.created_at.strftime("%Y-%m-%d") if b.created_at else "",
            }
        )
    return rows, total


def bill_pdf_bytes(bill_id: str) -> bytes:
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        bill = PatientBill.objects(id=ObjectId(bill_id)).first()
    except (InvalidId, TypeError):
        bill = None
    if bill is None:
        raise HTTPException(status_code=404, detail="Bill not found")
    patient = bill.patient
    return pdf_service.build_bill_pdf(
        bill,
        patient_name=patient.name or patient.user.name or "",
        patient_phone=patient.user.phone,
        company=get_site_settings(),
    )


def mark_paid_payload(form: dict) -> BillMarkPaid:
    mode = str(form.get("mode") or "").strip()
    if not mode:
        raise HTTPException(status_code=400, detail="Mode is required")
    return BillMarkPaid(mode=mode[:20], reference=(str(form.get("reference") or "")[:120] or None))


# ---------------------------------------------------------------- payments history
def list_payments(
    status: str | None, purpose: str | None, q: str | None,
    page: int, page_size: int,
) -> tuple[list[dict], int]:
    page, page_size = _clamp(page, page_size)
    base = AllPaymentsHistory.objects
    if status in ("CREATED", "PAID", "FAILED"):
        base = base.filter(status=status)
    if purpose in ("JOINING", "BILL", "OTHER"):
        base = base.filter(purpose=purpose)
    if q:
        from mongoengine import Q

        users = User.objects.filter(
            Q(phone__icontains=q) | Q(name__icontains=q)
        )
        base = base.filter(
            Q(razorpay_order_id__icontains=q)
            | Q(razorpay_payment_id__icontains=q)
            | Q(user__in=list(users))
        )
        if status in ("CREATED", "PAID", "FAILED"):
            base = base.filter(status=status)
        if purpose in ("JOINING", "BILL", "OTHER"):
            base = base.filter(purpose=purpose)
    total = base.count()
    rows = []
    for h in base.order_by("-created_at").skip((page - 1) * page_size).limit(page_size):
        rows.append(
            {
                "id": str(h.id),
                "user": f"{h.user.name or ''} ({h.user.phone})".strip(),
                "purpose": h.purpose or "—",
                "amount": (h.amount or 0) / 100,
                "status": h.status,
                "order_id": h.razorpay_order_id or "—",
                "payment_id": h.razorpay_payment_id or "—",
                "created": h.created_at.strftime("%Y-%m-%d %H:%M") if h.created_at else "",
            }
        )
    return rows, total


def set_joining_fee(admin: User, request: Request, form: dict) -> SiteSettings:
    """Joining fee setting (₹ form -> INTEGER PAISE) + audit."""
    value = str(form.get("amount_rupees") or "").strip()
    try:
        rupees = float(value)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid amount")
    if rupees < 0:
        raise HTTPException(status_code=400, detail="Amount must be >= 0")
    paise = int(round(rupees * 100))
    site = get_site_settings()
    site.joining_fee_amount = paise
    site.updated_at = utcnow()
    site.save()
    log_audit(
        request, admin, action="update", module="payments",
        target_id=str(site.id), summary=f"Joining fee -> ₹{rupees} ({paise} paise)",
    )
    return site
