"""Panel billing module: list/filter bills, generate (items ya duty-days),
finalize, mark paid (manual), PDF download. Logic: Phase-4 billing_service."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.models.user import User
from app.routes.panel._common import module_guard
from app.services import billing_service
from app.services import panel_finance_service as fin

router = APIRouter()


def _redirect(location: str, message: str, category: str = "success") -> Response:
    from fastapi.responses import RedirectResponse

    from app.services.panel_auth import set_flash

    resp = RedirectResponse(location, status_code=302)
    set_flash(resp, message, category)
    return resp


@router.get("/billing")
def billing_page(request: Request, user: User = Depends(module_guard)):
    from app.models.patient import PatientProfile
    from app.services.panel_render import render_panel

    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", fin.PAGE_SIZE_DEFAULT))
    except ValueError:
        page, page_size = 1, fin.PAGE_SIZE_DEFAULT
    status = request.query_params.get("status") or None
    q = request.query_params.get("q") or None
    rows, total = fin.list_bills(status, q, page, page_size)
    patients = [
        {"id": str(p.id), "label": f"{p.name or 'Patient'} — {p.user.phone}"}
        for p in PatientProfile.objects().order_by("name").limit(500)
    ]
    return render_panel(
        request, "admin/billing/page.html",
        {
            "rows": rows, "total": total, "page": page, "page_size": page_size,
            "path": "/admin/billing",
            "status": status or "", "q": q or "",
            "patients": patients,
        },
        admin=user,
    )


@router.post("/billing/generate")
async def billing_generate(request: Request, user: User = Depends(module_guard)):
    form = dict(await request.form())
    payload = fin.bill_payload_from_form(form)   # ₹ -> PAISE yahan hota hai
    bill = billing_service.generate_bill(payload, user)
    from app.services.audit_service import log_audit

    log_audit(
        request, user, action="generate", module="billing",
        target_id=str(bill.id),
        summary=f"{bill.bill_no} total={bill.total} paise ({bill.status})",
    )
    return _redirect("/admin/billing", f"Bill {bill.bill_no} generated (DRAFT)")


@router.post("/billing/{bill_id}/finalize")
def billing_finalize(
    request: Request, bill_id: str, user: User = Depends(module_guard),
):
    bill = _bill_or_404(bill_id)
    bill = billing_service.finalize_bill(bill)   # DRAFT -> UNPAID
    from app.services.audit_service import log_audit

    log_audit(request, user, action="finalize", module="billing",
              target_id=str(bill.id), summary=f"{bill.bill_no} -> UNPAID")
    return _redirect("/admin/billing", f"Bill {bill.bill_no} finalized (UNPAID)")


@router.post("/billing/{bill_id}/mark-paid")
async def billing_mark_paid(
    request: Request, bill_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    payload = fin.mark_paid_payload(form)
    bill = _bill_or_404(bill_id)
    bill = billing_service.mark_bill_paid(bill, payload, user)  # + MANUAL hist row
    from app.services.audit_service import log_audit

    log_audit(request, user, action="mark_paid", module="billing",
              target_id=str(bill.id),
              summary=f"{bill.bill_no} {payload.mode} ref={payload.reference or '-'}")
    return _redirect("/admin/billing", f"Bill {bill.bill_no} marked PAID")


@router.get("/billing/{bill_id}/pdf")
def billing_pdf(bill_id: str, user: User = Depends(module_guard)) -> Response:
    pdf_bytes = fin.bill_pdf_bytes(bill_id)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="bill.pdf"'},
    )


def _bill_or_404(bill_id: str):
    from bson import ObjectId
    from bson.errors import InvalidId

    from app.models.money import PatientBill

    try:
        bill = PatientBill.objects(id=ObjectId(bill_id)).first()
    except (InvalidId, TypeError):
        bill = None
    if bill is None:
        raise HTTPException(status_code=404, detail="Bill not found")
    return bill
