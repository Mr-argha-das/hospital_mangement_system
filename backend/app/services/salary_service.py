"""Salary service — PURE formula function (unit-testable) + monthly generate.

FORMULA (docs/salary.md mein bhi):
    base = present_days x per_day_rate
    net  = base - advance - deductions + bonus
Saara paisa INTEGER PAISE (rule 5). Half-day/overtime koi rule nahi diya
(Open Questions) — v1: punch_in wala din = poora present day.
"""
from datetime import date, datetime, timezone

from fastapi import HTTPException

from app.models.nurse import NurseAttendance, NurseConsent, NurseDuty, NurseSalary
from app.models.user import User


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------- pure formula
def calculate_salary(
    present_days: int,
    per_day_rate_paise: int,
    advance_paise: int = 0,
    deductions_paise: int = 0,
    bonus_paise: int = 0,
) -> dict:
    """PURE — koi DB, koi side-effect. Saare inputs INTEGER PAISE.

    - base  = present_days x per_day_rate  (absences billed nahi)
    - net   = base - advance - deductions + bonus
    - net negative ho sakta hai (advance > base) — pure function clamp NAHI karti.
    """
    base = int(present_days) * int(per_day_rate_paise)
    advance = int(advance_paise)
    deductions = int(deductions_paise)
    bonus = int(bonus_paise)
    net = base - advance - deductions + bonus
    return {
        "base": base,
        "advance": advance,
        "deductions": deductions,
        "bonus": bonus,
        "net": net,
    }


def recompute_net(salary: NurseSalary) -> None:
    """Stored fields se net dobara (advance/deductions/bonus badalne par)."""
    salary.net = (
        int(salary.base or 0)
        - int(salary.advance or 0)
        - int(salary.deductions or 0)
        + int(salary.bonus or 0)
    )


# ---------------------------------------------------------------- month helpers
def month_range(month: str) -> tuple[date, date]:
    year, mon = map(int, month.split("-"))
    start = date(year, mon, 1)
    end = date(year + 1, 1, 1) if mon == 12 else date(year, mon + 1, 1)
    return start, end


def present_days_for(nurse: User, month: str) -> int:
    """Month mein kitne din attendance (punch_in) hui."""
    start, end = month_range(month)
    rows = NurseAttendance.objects(
        nurse=nurse, date__gte=start, date__lt=end, punch_in_at__ne=None
    )
    return len({r.date for r in rows})


def salary_basis(nurse: User) -> dict:
    """Use verified monthly consent salary when present; otherwise latest daily duty rate."""
    consent = NurseConsent.objects(nurse=nurse, admin_verified=True).first()
    monthly_amount = int(consent.salary or 0) if consent else 0
    if monthly_amount > 0:
        return {"kind": "MONTHLY", "rate_paise": monthly_amount}
    duty = NurseDuty.objects(nurse=nurse).order_by("-created_at").first()
    return {"kind": "DAILY", "rate_paise": int(duty.price_perday or 0) if duty else 0}


def monthly_salary_base(monthly_amount_paise: int, present_days: int, calendar_days: int) -> int:
    """Prorate an agreed monthly rate by attended days in the calendar month."""
    if calendar_days <= 0:
        raise ValueError("calendar_days must be positive")
    if present_days <= 0 or monthly_amount_paise <= 0:
        return 0
    return (int(monthly_amount_paise) * int(present_days) + calendar_days // 2) // calendar_days


# ---------------------------------------------------------------- generate / admin
def generate_monthly(month: str) -> dict:
    """Us month ki attendance wali har nurse ke liye salary row —
    IDEMPOTENT (nurse+month unique): dobara chalane par rows duplicate nahi,
    sirf earnings (base/bonus/net) refresh hoti hai; advance/deductions/status/
    payment untouched rehte hain."""
    start, end = month_range(month)
    atts = NurseAttendance.objects(date__gte=start, date__lt=end, punch_in_at__ne=None)

    nurse_ids: set[str] = set()
    for a in atts:
        nurse_ids.add(str(a.nurse.id))

    created = updated = 0
    for nurse_id in sorted(nurse_ids):
        nurse = User.objects(id=nurse_id).first()
        if nurse is None:
            continue
        days = present_days_for(nurse, month)
        basis = salary_basis(nurse)
        if basis["kind"] == "MONTHLY":
            base = monthly_salary_base(basis["rate_paise"], days, (end - start).days)
            calc = {"base": base, "advance": 0, "deductions": 0, "bonus": 0, "net": base}
        else:
            calc = calculate_salary(days, basis["rate_paise"])

        row = NurseSalary.objects(nurse=nurse, month=month).first()
        if row is None:
            NurseSalary(
                nurse=nurse, month=month, status="PENDING", **calc
            ).save()
            created += 1
        else:
            # earnings refresh — advance/deductions/status/payment nahi chhute
            row.base = calc["base"]
            row.bonus = int(row.bonus or 0)
            recompute_net(row)
            row.updated_at = utcnow()
            row.save()
            updated += 1
    return {"month": month, "generated": created, "refreshed": updated}


# ---------------------------------------------------------------- nurse advance
def request_advance(nurse: User, amount_paise: int) -> NurseSalary:
    """Amount > 0 (schema) + ek hi PENDING advance at a time -> 409."""
    month = utcnow().strftime("%Y-%m")
    salary = NurseSalary.objects(nurse=nurse, month=month).first()
    if salary is None:
        raise HTTPException(status_code=404, detail="No salary record for this month")
    if salary.status == "PENDING" and (salary.advance or 0) > 0:
        raise HTTPException(status_code=409, detail="Advance already requested this month")
    salary.advance = int(amount_paise)
    salary.status = "PENDING"
    recompute_net(salary)
    salary.updated_at = utcnow()
    salary.save()
    return salary


def approve_advance(salary: NurseSalary) -> NurseSalary:
    if salary.status != "PENDING" or (salary.advance or 0) <= 0:
        raise HTTPException(status_code=409, detail="No pending advance to approve")
    salary.status = "APPROVED"
    salary.updated_at = utcnow()
    salary.save()
    return salary


def reject_advance(salary: NurseSalary) -> NurseSalary:
    if salary.status != "PENDING" or (salary.advance or 0) <= 0:
        raise HTTPException(status_code=409, detail="No pending advance to reject")
    salary.advance = 0          # advance hataya — nurse dobara request kar sakegi
    salary.status = "REJECTED"
    recompute_net(salary)
    salary.updated_at = utcnow()
    salary.save()
    return salary


def adjust(
    salary: NurseSalary, deductions_paise: int, bonus_paise: int
) -> NurseSalary:
    """Admin adjustment: deductions/bonus set (INTEGER PAISE) + net recompute."""
    if int(deductions_paise) < 0 or int(bonus_paise) < 0:
        raise HTTPException(status_code=400, detail="deductions/bonus >= 0 honi chahiye")
    salary.deductions = int(deductions_paise)
    salary.bonus = int(bonus_paise)
    recompute_net(salary)
    salary.updated_at = utcnow()
    salary.save()
    return salary


def mark_paid(salary: NurseSalary, mode: str, reference: str | None) -> NurseSalary:
    if salary.status == "PAID":
        raise HTTPException(status_code=409, detail="Already marked paid")
    salary.status = "PAID"
    salary.payment_mode = mode
    salary.payment_reference = reference
    salary.updated_at = utcnow()
    salary.save()
    return salary


def salary_out(s: NurseSalary) -> dict:
    return {
        "id": str(s.id),
        "month": s.month,
        "base": s.base,
        "advance": s.advance,
        "deductions": s.deductions,
        "bonus": s.bonus,
        "net": s.net,
        "status": s.status,
        "payment_mode": s.payment_mode,
        "payment_reference": s.payment_reference,
    }
