"""Panel attendance: monthly grid (present/absent/late), punches list (GPS map
link + face score), manual correction (method=MANUAL + reason + audit).

LATE rule v1 (Open Question — expected shift start times are not in the model):
  DAY shift   -> punch_in 09:00 ya uske baad = LATE
  NIGHT shift -> punch_in 21:00 ya uske baad = LATE
  24_HOURS/FLEX/koi duty nahi -> kabhi LATE nahi
"""
from datetime import date, datetime, timedelta

from fastapi import HTTPException, Request

from app.models.nurse import NurseAttendance, NurseDuty, NurseProfile, utcnow
from app.models.user import User
from app.services.audit_service import log_audit

# v1 thresholds (hour of punch_in) — Open Question mein documented
LATE_HOURS = {"DAY": 9, "NIGHT": 21}


def _parse_month(month: str | None) -> tuple[int, int]:
    if month:
        try:
            year, mon = map(int, month.split("-"))
            if not (1 <= mon <= 12 and 2000 <= year <= 2100):
                raise ValueError
            return year, mon
        except ValueError:
            raise HTTPException(status_code=400, detail="Month must be YYYY-MM")
    now = utcnow()
    return now.year, now.month


def _month_bounds(year: int, mon: int) -> tuple[date, date]:
    start = date(year, mon, 1)
    end = date(year + 1, 1, 1) if mon == 12 else date(year, mon + 1, 1)
    return start, end


def _primary_shift(nurse: User) -> str | None:
    duty = NurseDuty.objects(nurse=nurse, is_active=True).order_by("-created_at").first()
    return duty.shift if duty else None


def _is_late(punch_in: datetime, shift: str | None) -> bool:
    threshold = LATE_HOURS.get(shift or "")
    if threshold is None:
        return False
    return punch_in.hour >= threshold


def month_grid(nurse: User, month: str | None) -> dict:
    """Calendar grid: har din ke liye PRESENT | LATE | ABSENT | FUTURE."""
    year, mon = _parse_month(month)
    start, end = _month_bounds(year, mon)
    today = utcnow().date()

    atts = {
        a.date: a
        for a in NurseAttendance.objects(nurse=nurse, date__gte=start, date__lt=end)
    }
    shift = _primary_shift(nurse)

    days_in_month = (end - start).days
    cells = []
    counts = {"present": 0, "late": 0, "absent": 0, "future": 0}
    for offset in range(days_in_month):
        day = start + timedelta(days=offset)
        row = atts.get(day)
        if day > today:
            status = "FUTURE"
        elif row is not None and row.punch_in_at is not None:
            if _is_late(row.punch_in_at, shift):
                status = "LATE"
            else:
                status = "PRESENT"
        else:
            status = "ABSENT"
        counts[status.lower() if status != "FUTURE" else "future"] += 1
        cells.append({"day": day.day, "status": status, "date": day.isoformat()})

    # weeks mein todho (7 columns — calendar view)
    weeks: list[list[dict]] = []
    first_weekday = start.weekday()  # Mon=0
    current: list[dict] = [{"empty": True}] * first_weekday
    for cell in cells:
        current.append(cell)
        if len(current) == 7:
            weeks.append(current)
            current = []
    if current:
        weeks.append(current + [{"empty": True}] * (7 - len(current)))

    return {
        "year": year,
        "month": mon,
        "month_str": f"{year:04d}-{mon:02d}",
        "weeks": weeks,
        "counts": counts,
        "shift": shift,
    }


def punches(nurse: User, month: str | None) -> list[dict]:
    """Us month ke punches: GPS map link + face score + method."""
    year, mon = _parse_month(month)
    start, end = _month_bounds(year, mon)
    rows = []
    now = utcnow()
    for a in NurseAttendance.objects(
        nurse=nurse, date__gte=start, date__lt=end
    ).order_by("date"):
        map_link = None
        if a.latitude is not None and a.longitude is not None:
            map_link = (
                "https://www.openstreetmap.org/"
                f"?mlat={a.latitude}&mlon={a.longitude}#map=17/{a.latitude}/{a.longitude}"
            )
        worked_minutes = None
        if a.punch_in_at is not None:
            end_at = a.punch_out_at or now
            worked_minutes = max(0, int((end_at - a.punch_in_at).total_seconds() // 60))
        rows.append(
            {
                "id": str(a.id),
                "date": a.date,
                "punch_in": a.punch_in_at,
                "punch_out": a.punch_out_at,
                "method": a.method,
                "face_score": a.face_score,
                "latitude": a.latitude,
                "longitude": a.longitude,
                "accuracy": a.accuracy,
                "map_link": map_link,
                "worked_minutes": worked_minutes,
            }
        )
    return rows


def worked_time_label(minutes: int) -> str:
    hours, remainder = divmod(minutes, 60)
    return f"{hours}h {remainder:02d}m"


def _parse_dt(value: str | None, field: str) -> datetime | None:
    value = (value or "").strip()
    if not value:
        return None
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    raise HTTPException(status_code=400, detail=f"{field} is an invalid datetime")


def correct(admin: User, request: Request, form: dict) -> dict:
    """Manual correction: upsert nurse+date attendance, method=MANUAL,
    reason ZARURI (>=3 chars) — audit row bhi banti hai."""
    reason = str(form.get("reason") or "").strip()
    if len(reason) < 3:
        raise HTTPException(status_code=400, detail="Reason is required")

    nurse_id = str(form.get("nurse_id") or "").strip()
    try:
        from bson import ObjectId

        nurse = User.objects(id=ObjectId(nurse_id), role="NURSE").first()
    except Exception:
        nurse = None
    if nurse is None:
        raise HTTPException(status_code=404, detail="Nurse not found")

    day_str = str(form.get("date") or "").strip()
    try:
        day = datetime.strptime(day_str, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="Date must be YYYY-MM-DD")
    if day > utcnow().date():
        raise HTTPException(status_code=400, detail="Future dates cannot be corrected")

    punch_in = _parse_dt(form.get("punch_in"), "punch_in")
    punch_out = _parse_dt(form.get("punch_out"), "punch_out")
    if punch_in and punch_out and punch_out < punch_in:
        raise HTTPException(status_code=400, detail="punch_out cannot be before punch_in")

    row = NurseAttendance.objects(nurse=nurse, date=day).first()
    created = row is None
    if row is None:
        row = NurseAttendance(nurse=nurse, date=day)
    if punch_in is not None:
        row.punch_in_at = punch_in
    if punch_out is not None:
        row.punch_out_at = punch_out
    row.method = "MANUAL"
    row.save()

    log_audit(
        request, admin, action="attendance_correct", module="attendance",
        target_id=str(row.id),
        summary=(
            f"{nurse.phone} {day} method=MANUAL "
            f"in={punch_in or '-'} out={punch_out or '-'} — {reason}"
        ),
    )
    return {
        "detail": "Attendance corrected" if not created else "Attendance created",
        "attendance_id": str(row.id),
    }


def nurse_choices() -> list[dict]:
    """Dropdown ke liye nurse list (bounded 500)."""
    profiles = NurseProfile.objects().order_by("created_at").limit(500)
    return [
        {
            "id": str(p.user.id),
            "label": f"{p.user.name or 'Nurse'} — {p.user.phone}",
        }
        for p in profiles
    ]
