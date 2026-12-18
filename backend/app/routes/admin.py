"""Admin routes (prefix /admin) — Phase 3: live duty map; Phase 4: salary admin.
UI Phase 5 mein aayega; abhi sirf APIs.

PHASE 5 TODO:
  - GET /admin/nurse/{id}/face/reset  (template reset for re-enrollment)
  - baaki admin CRUD routers (users, nurses, approvals, ...)
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from app.core.dependencies import require_permission
from app.models.nurse import NurseDuty, NurseLiveLocation, NurseSalary
from app.models.user import User
from app.schemas.salary import SalaryGenerateIn, SalaryMarkPaidIn
from app.services import salary_service
from app.services.face_service import STALE_AFTER_SECONDS

router = APIRouter(prefix="/admin", tags=["admin"])

# 26-module permission system ke modules
attendance_admin = require_permission("attendance")
salary_admin = require_permission("salary")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.get("/duty/live")
def duty_live(admin: User = Depends(attendance_admin)) -> dict:
    """Abhi duty par (checked-in) nurses + last known location.
    Logic `attendance_service.get_on_duty_locations` (Phase-5 panel bhi reuse)."""
    from app.services.attendance_service import get_on_duty_locations

    return get_on_duty_locations()


# ---------------------------------------------------------------- salary admin (Phase 4)
def _salary_or_404(salary_id: str) -> NurseSalary:
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        row = NurseSalary.objects(id=ObjectId(salary_id)).first()
    except (InvalidId, TypeError):
        row = None
    if row is None:
        raise HTTPException(status_code=404, detail="Salary record not found")
    return row


@router.post("/salary/generate", status_code=201)
def salary_generate(
    payload: SalaryGenerateIn, admin: User = Depends(salary_admin)
) -> dict:
    """Month ki attendance wali har nurse ki salary — idempotent (nurse+month)."""
    return salary_service.generate_monthly(payload.month)


@router.post("/salary/{salary_id}/advance-approve")
def salary_advance_approve(
    salary_id: str, admin: User = Depends(salary_admin)
) -> dict:
    row = salary_service.approve_advance(_salary_or_404(salary_id))
    return {"detail": "Advance approved", "salary": salary_service.salary_out(row)}


@router.post("/salary/{salary_id}/advance-reject")
def salary_advance_reject(
    salary_id: str, admin: User = Depends(salary_admin)
) -> dict:
    row = salary_service.reject_advance(_salary_or_404(salary_id))
    return {"detail": "Advance rejected", "salary": salary_service.salary_out(row)}


@router.post("/salary/{salary_id}/mark-paid")
def salary_mark_paid(
    salary_id: str,
    payload: SalaryMarkPaidIn,
    admin: User = Depends(salary_admin),
) -> dict:
    row = salary_service.mark_paid(
        _salary_or_404(salary_id), payload.mode, payload.reference
    )
    return {"detail": "Salary marked paid", "salary": salary_service.salary_out(row)}
