"""Excel exports (openpyxl) — /admin/export/excel.

MONEY RULE: Excel cells PAISE mein (header mein likha hota hai) — API/UI se
consistent raw integers.

FORMULA-INJECTION GUARD (OWASP): agar cell ki string `=`, `+`, `-` ya `@`
se shuru ho (jaise `=cmd|'/c calc'!A0`), to aage apostrophe lagaya jata hai
taaki Excel usse formula na samjhe. Har string cell guard se guzarta hai.
"""
import re
from io import BytesIO

from openpyxl import Workbook

FORMULA_LEAD_CHARS = ("=", "+", "-", "@")


def _safe(value) -> str | int | float | None:
    """Ek cell ko formula-injection se bachao."""
    if value is None:
        return ""
    if isinstance(value, str) and value[:1] in FORMULA_LEAD_CHARS:
        return "'" + value          # Excel ise literal text samjhega
    return value


def _finish(wb: Workbook) -> bytes:
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _write_sheet(ws, headers: list[str], rows: list[list]) -> None:
    ws.append(headers)
    for row in rows:
        ws.append([_safe(cell) for cell in row])


def nurses_xlsx() -> bytes:
    from app.models.nurse import NurseProfile

    wb = Workbook()
    ws = wb.active
    ws.title = "nurses"
    rows = []
    for n in NurseProfile.objects().order_by("created_at"):
        u = n.user
        rows.append([
            u.phone, u.name or "",
            n.verification_status or "", n.police_verification_status or "",
            bool(u.is_active),
            n.created_at.strftime("%Y-%m-%d") if n.created_at else "",
        ])
    _write_sheet(
        ws,
        ["phone", "name", "verification", "police_verification", "is_active",
         "created_at"],
        rows,
    )
    return _finish(wb)


def attendance_xlsx(month: str | None) -> bytes:
    from datetime import date as _date

    from app.models.nurse import NurseAttendance

    wb = Workbook()
    ws = wb.active
    ws.title = "attendance"
    base = NurseAttendance.objects
    if month:
        year, mon = int(month[:4]), int(month[5:7])
        start = _date(year, mon, 1)
        end = _date(year + (mon == 12), (mon % 12) + 1, 1)
        base = base.filter(date__gte=start, date__lt=end)
    rows = []
    for a in base.order_by("-date").limit(50_000):
        u = a.nurse
        rows.append([
            a.date.strftime("%Y-%m-%d") if a.date else "",
            u.phone, u.name or "",
            a.punch_in_at.strftime("%H:%M") if a.punch_in_at else "",
            a.punch_out_at.strftime("%H:%M") if a.punch_out_at else "",
            a.method or "",
        ])
    _write_sheet(
        ws,
        ["date", "nurse_phone", "nurse_name", "punch_in", "punch_out", "method"],
        rows,
    )
    return _finish(wb)


def salary_xlsx(month: str) -> bytes:
    from app.models.nurse import NurseSalary

    wb = Workbook()
    ws = wb.active
    ws.title = "salary"
    rows = []
    for s in NurseSalary.objects(month=month).order_by("created_at"):
        u = s.nurse
        rows.append([
            u.phone, u.name or "", s.month,
            int(s.base or 0), int(s.advance or 0), int(s.deductions or 0),
            int(s.bonus or 0), int(s.net or 0),          # SAB PAISE
            s.status, s.payment_mode or "", s.payment_reference or "",
        ])
    _write_sheet(
        ws,
        ["nurse_phone", "nurse_name", "month", "base_paise", "advance_paise",
         "deductions_paise", "bonus_paise", "net_paise", "status",
         "payment_mode", "payment_reference"],
        rows,
    )
    return _finish(wb)


def payments_xlsx() -> bytes:
    from app.models.money import AllPaymentsHistory

    wb = Workbook()
    ws = wb.active
    ws.title = "payments"
    rows = []
    for h in AllPaymentsHistory.objects.order_by("-created_at").limit(50_000):
        u = h.user
        rows.append([
            h.created_at.strftime("%Y-%m-%d %H:%M") if h.created_at else "",
            u.phone, u.name or "", h.purpose or "",
            int(h.amount or 0),                        # PAISE
            h.status, h.razorpay_order_id or "", h.razorpay_payment_id or "",
        ])
    _write_sheet(
        ws,
        ["created_at", "user_phone", "user_name", "purpose", "amount_paise",
         "status", "order_id", "payment_id"],
        rows,
    )
    return _finish(wb)


def patients_xlsx() -> bytes:
    from app.models.patient import PatientProfile

    wb = Workbook()
    ws = wb.active
    ws.title = "patients"
    rows = []
    for p in PatientProfile.objects().order_by("created_at"):
        u = p.user
        rows.append([
            u.phone, p.name or u.name or "",
            p.age if p.age is not None else "",
            p.gender or "", p.address or "", p.diagnosis or "",
            bool(u.is_active),
        ])
    _write_sheet(
        ws,
        ["phone", "name", "age", "gender", "address", "diagnosis", "is_active"],
        rows,
    )
    return _finish(wb)


EXPORT_KINDS = {"nurses", "attendance", "salary", "payments", "patients"}


def build(kind: str, month: str | None = None) -> tuple[str, bytes]:
    """kind -> (filename, xlsx bytes). Unknown kind -> 400."""
    from datetime import datetime

    from fastapi import HTTPException

    if kind not in EXPORT_KINDS:
        raise HTTPException(status_code=400, detail="Unknown export kind")
    if month and not re.fullmatch(r"\d{4}-\d{2}", month):
        raise HTTPException(status_code=400, detail="Month YYYY-MM hona chahiye")
    if kind == "attendance":
        m = month or datetime.now().strftime("%Y-%m")
        return f"attendance-{m}.xlsx", attendance_xlsx(m)
    if kind == "salary":
        m = month or datetime.now().strftime("%Y-%m")
        return f"salary-{m}.xlsx", salary_xlsx(m)
    return f"{kind}.xlsx", {"nurses": nurses_xlsx,
                            "payments": payments_xlsx,
                            "patients": patients_xlsx}[kind]()
