"""Panel salary module: month view, generate, adjust (deductions/bonus),
mark paid, advance approve/reject, admin payslip PDF download.
Business logic: Phase-4 salary_service + pdf_service reuse; yahan audit."""
from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response

from app.models.user import User
from app.routes.panel._common import module_guard
from app.services import panel_finance_service as fin
from app.services import salary_service

router = APIRouter()


def _redirect(location: str, message: str, category: str = "success") -> Response:
    from fastapi.responses import RedirectResponse

    from app.services.panel_auth import set_flash

    resp = RedirectResponse(location, status_code=302)
    set_flash(resp, message, category)
    return resp


def _page_url(month: str) -> str:
    return f"/admin/salary?month={month}"


@router.get("/salary")
def salary_page(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    month = fin.valid_month(request.query_params.get("month"))
    rows = fin.salary_rows(month)
    return render_panel(
        request, "admin/salary/page.html",
        {"month": month, "rows": rows},
        admin=user,
    )


@router.post("/salary/generate-month")
async def salary_generate(request: Request, user: User = Depends(module_guard)):
    form = dict(await request.form())
    month = fin.valid_month(form.get("month"))
    result = salary_service.generate_monthly(month)
    from app.services.audit_service import log_audit

    log_audit(
        request, user, action="generate", module="salary",
        summary=f"Month {month}: {result['generated']} created, "
                f"{result['refreshed']} refreshed",
    )
    return _redirect(
        _page_url(month),
        f"Generated {result['generated']}, refreshed {result['refreshed']}",
    )


@router.post("/salary/{salary_id}/adjust")
async def salary_adjust(
    request: Request, salary_id: str, user: User = Depends(module_guard),
):
    """Adjust deductions/bonus (₹ form -> PAISE) + net recompute."""
    form = dict(await request.form())

    def _rupees(key: str) -> int:
        value = str(form.get(key) or "").strip() or "0"
        try:
            return int(round(float(value) * 100))
        except ValueError:
            raise HTTPException(status_code=400, detail="Amount invalid hai")

    row = _salary_or_404(salary_id)
    row = salary_service.adjust(row, _rupees("deductions"), _rupees("bonus"))
    from app.services.audit_service import log_audit

    log_audit(
        request, user, action="adjust", module="salary",
        target_id=str(row.id),
        summary=f"{row.month} ded={row.deductions} bonus={row.bonus} net={row.net}",
    )
    return _redirect(_page_url(row.month), "Salary adjusted")


@router.post("/salary/{salary_id}/pay")
async def salary_mark_paid(
    request: Request, salary_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    mode = str(form.get("mode") or "").strip()
    if not mode:
        raise HTTPException(status_code=400, detail="Payment mode is required")
    reference = str(form.get("reference") or "").strip() or None
    row = _salary_or_404(salary_id)
    row = salary_service.mark_paid(row, mode[:20], reference)
    from app.services.audit_service import log_audit

    log_audit(
        request, user, action="mark_paid", module="salary",
        target_id=str(row.id),
        summary=f"{row.month} {row.nurse.phone} {mode} ref={reference or '-'}",
    )
    return _redirect(_page_url(row.month), "Salary marked paid")


@router.post("/salary/{salary_id}/approve-advance")
def salary_advance_approve(
    request: Request, salary_id: str, user: User = Depends(module_guard),
):
    row = _salary_or_404(salary_id)
    row = salary_service.approve_advance(row)
    from app.services.audit_service import log_audit

    log_audit(request, user, action="advance_approve", module="salary",
              target_id=str(row.id),
              summary=f"{row.month} {row.nurse.phone} advance={row.advance}")
    return _redirect(_page_url(row.month), "Advance approved")


@router.post("/salary/{salary_id}/reject-advance")
def salary_advance_reject(
    request: Request, salary_id: str, user: User = Depends(module_guard),
):
    row = _salary_or_404(salary_id)
    row = salary_service.reject_advance(row)
    from app.services.audit_service import log_audit

    log_audit(request, user, action="advance_reject", module="salary",
              target_id=str(row.id),
              summary=f"{row.month} {row.nurse.phone} advance rejected")
    return _redirect(_page_url(row.month), "Advance rejected")


@router.get("/salary/payslip")
def admin_payslip(
    nurse_id: str, month: str, user: User = Depends(module_guard),
) -> Response:
    """Admin payslip download (module_guard = salary permission)."""
    month = fin.valid_month(month)
    pdf_bytes = fin.admin_payslip_pdf(nurse_id, month)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="payslip-{month}.pdf"'
        },
    )


def _salary_or_404(salary_id: str):
    from bson import ObjectId
    from bson.errors import InvalidId

    from app.models.nurse import NurseSalary

    try:
        row = NurseSalary.objects(id=ObjectId(salary_id)).first()
    except (InvalidId, TypeError):
        row = None
    if row is None:
        raise HTTPException(status_code=404, detail="Salary record not found")
    return row
