"""Payslip PDF (prefix /api/nurse/salary) — GET /{month}/payslip.
Hamesha APNI payslip (token se) — doosri nurse ki kabhi nahi."""
from fastapi import APIRouter, Depends, HTTPException, Path, Response

from app.core.dependencies import require_roles
from app.models.nurse import NurseSalary
from app.models.settings import get_site_settings
from app.models.user import Role, User
from app.services import pdf_service, salary_service

router = APIRouter(prefix="/api/nurse/salary", tags=["payslip"])

MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


@router.get("/{month}/payslip")
def payslip(
    month: str = Path(pattern=MONTH_PATTERN),
    user: User = Depends(require_roles(Role.NURSE)),
) -> Response:
    salary = NurseSalary.objects(nurse=user, month=month).first()
    if salary is None:
        # doosri nurse ki row yahan kabhi nahi milti — hamesha apni
        raise HTTPException(status_code=404, detail="No salary record for this month")
    present = salary_service.present_days_for(user, month)
    pdf_bytes = pdf_service.build_payslip_pdf(
        salary,
        nurse_name=user.name or user.phone,
        present_days=present,
        company=get_site_settings(),
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="payslip-{month}.pdf"'
        },
    )
