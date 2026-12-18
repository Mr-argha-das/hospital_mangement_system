"""Billing routes (prefix /billing).

Admin (permission `billing`): generate/edit/finalize/mark-paid/list.
Patient (role PATIENT): apne bills + PDF — sirf apne.
"""
from fastapi import APIRouter, Depends, HTTPException, Response

from app.core.dependencies import get_current_user, require_permission, require_roles
from app.core.permissions import has_permission
from app.models.money import PatientBill
from app.models.patient import PatientProfile
from app.models.settings import get_site_settings
from app.models.user import Role, User
from app.schemas.billing import BillGenerate, BillMarkPaid, BillUpdate
from app.services import billing_service, pdf_service

router = APIRouter(prefix="/billing", tags=["billing"])

billing_admin = require_permission("billing")


def _get_bill_or_404(bill_id: str) -> PatientBill:
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        bill = PatientBill.objects(id=ObjectId(bill_id)).first()
    except (InvalidId, TypeError):
        bill = None
    if bill is None:
        raise HTTPException(status_code=404, detail="Bill not found")
    return bill


def _patient_or_billing_admin(user: User, bill: PatientBill) -> None:
    """Patient sirf APNA bill; admin jiske paas billing permission; warna 403/404."""
    if user.role == Role.PATIENT:
        profile = PatientProfile.objects(user=user).first()
        if profile is None or bill.patient.id != profile.id:
            raise HTTPException(status_code=404, detail="Bill not found")
    elif not has_permission(user, "billing"):
        raise HTTPException(status_code=403, detail="Permission denied")


# ---------------------------------------------------------------- admin (permission: billing)
@router.post("/generate", status_code=201)
def generate(payload: BillGenerate, admin: User = Depends(billing_admin)) -> dict:
    bill = billing_service.generate_bill(payload, admin)
    return {"detail": "Bill generated", "bill": billing_service.bill_out(bill)}


@router.get("/list")
def bill_list(
    status: str | None = None,
    patient_id: str | None = None,
    admin: User = Depends(billing_admin),
) -> dict:
    qs = PatientBill.objects().order_by("-created_at").limit(200)
    if status:
        qs = qs.filter(status=status)
    if patient_id:
        qs = qs.filter(patient=patient_id)
    return {"bills": [billing_service.bill_out(b, include_items=False) for b in qs]}


@router.put("/{bill_id}")
def bill_update(
    bill_id: str, payload: BillUpdate, admin: User = Depends(billing_admin)
) -> dict:
    bill = _get_bill_or_404(bill_id)
    bill = billing_service.update_bill(bill, payload)
    return {"detail": "Bill updated", "bill": billing_service.bill_out(bill)}


@router.post("/{bill_id}/finalize")
def bill_finalize(bill_id: str, admin: User = Depends(billing_admin)) -> dict:
    bill = billing_service.finalize_bill(_get_bill_or_404(bill_id))
    return {"detail": "Bill finalized (UNPAID)", "bill": billing_service.bill_out(bill)}


@router.post("/{bill_id}/mark-paid")
def bill_mark_paid(
    bill_id: str, payload: BillMarkPaid, admin: User = Depends(billing_admin)
) -> dict:
    """Manual cash/UPI entry — history mein MANUAL-* row bhi banti hai."""
    bill = billing_service.mark_bill_paid(_get_bill_or_404(bill_id), payload, admin)
    return {"detail": "Bill marked paid", "bill": billing_service.bill_out(bill)}


# ---------------------------------------------------------------- patient (own only)
@router.get("/my")
def my_bills(user: User = Depends(require_roles(Role.PATIENT))) -> dict:
    profile = PatientProfile.objects(user=user).first()
    if profile is None:
        return {"bills": []}
    qs = PatientBill.objects(patient=profile).order_by("-created_at")
    return {"bills": [billing_service.bill_out(b, include_items=False) for b in qs]}


@router.get("/{bill_id}")
def bill_detail(bill_id: str, user: User = Depends(get_current_user)) -> dict:
    bill = _get_bill_or_404(bill_id)
    _patient_or_billing_admin(user, bill)
    return {"bill": billing_service.bill_out(bill)}


@router.get("/{bill_id}/pdf")
def bill_pdf(bill_id: str, user: User = Depends(get_current_user)) -> Response:
    """PDF download — patient sirf apna; billing-admin koi bhi; nurse etc -> 403."""
    bill = _get_bill_or_404(bill_id)
    _patient_or_billing_admin(user, bill)
    patient = bill.patient
    patient_user = patient.user
    pdf_bytes = pdf_service.build_bill_pdf(
        bill,
        patient_name=patient.name or patient_user.name or "",
        patient_phone=patient_user.phone,
        company=get_site_settings(),
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="bill-{bill.bill_no}.pdf"'
        },
    )
