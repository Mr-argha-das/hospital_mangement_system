"""Shared attendance/duty service — manual duty check-in/out AUR face punch
dono isi se guzarte hain (one shared service, dono consistent).

- apply_check_in : duty.check_in + aaj ki NurseAttendance (punch_in_at)
- apply_check_out: duty.check_out + attendance (punch_out_at)
- haversine      : radius check (geopy nahi chahiye)
"""
import math
from datetime import date, datetime, timezone

from fastapi import HTTPException

from app.models.nurse import NurseAttendance, NurseDuty
from app.models.user import User

# GPS accuracy isse kharab = punch/ping reject (prompt rule)
MAX_GPS_ACCURACY_METERS = 1000.0


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Do GPS points ke beech distance in meters (WGS84 sphere approximation)."""
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def get_active_duty(nurse: User) -> NurseDuty | None:
    return NurseDuty.objects(nurse=nurse, is_active=True).order_by("-duty_start").first()


def get_today_attendance(nurse: User) -> NurseAttendance | None:
    return NurseAttendance.objects(nurse=nurse, date=utcnow().date()).first()


def apply_check_in(
    nurse: User,
    duty: NurseDuty | None,
    method: str,
    latitude: float | None = None,
    longitude: float | None = None,
    accuracy: float | None = None,
    address: str | None = None,
    face_score: float | None = None,
) -> NurseAttendance:
    """Attendance row upsert + duty.check_in (agar abhi set nahi hai)."""
    att = get_today_attendance(nurse)
    if att is None:
        att = NurseAttendance(nurse=nurse, date=utcnow().date())
    att.punch_in_at = utcnow()
    att.method = method
    if latitude is not None:
        att.latitude = latitude
    if longitude is not None:
        att.longitude = longitude
    if accuracy is not None:
        att.accuracy = accuracy
    if address is not None:
        att.address = address
    if face_score is not None:
        att.face_score = face_score
    att.save()

    if duty is not None and duty.check_in is None:
        duty.check_in = utcnow()
        duty.save()
    return att


def apply_check_out(
    nurse: User,
    duty: NurseDuty | None,
    method: str,
    latitude: float | None = None,
    longitude: float | None = None,
    accuracy: float | None = None,
    address: str | None = None,
    face_score: float | None = None,
) -> NurseAttendance:
    """Punch-out + duty.check_out. Guard: punch-in hona chahiye (409)."""
    att = get_today_attendance(nurse)
    if att is None:
        att = NurseAttendance(nurse=nurse, date=utcnow().date())
    if att.punch_in_at is None:
        # backfill: duty par check-in hai par attendance row nahi (legacy data)
        if duty is not None and duty.check_in is not None:
            att.punch_in_at = duty.check_in
        else:
            raise HTTPException(status_code=409, detail="Punch-in nahi mila — pehle punch-in karein")
    if att.punch_out_at is not None:
        raise HTTPException(status_code=409, detail="Aaj ka punch-out ho chuka hai")

    att.punch_out_at = utcnow()
    att.method = method
    if latitude is not None:
        att.latitude = latitude
    if longitude is not None:
        att.longitude = longitude
    if accuracy is not None:
        att.accuracy = accuracy
    if address is not None:
        att.address = address
    if face_score is not None:
        att.face_score = face_score
    att.save()

    if duty is not None and duty.check_out is None:
        duty.check_out = utcnow()
        duty.save()
    return att


def get_on_duty_locations() -> dict:
    """Abhi duty par (checked-in) nurses + last known location.
    Phase-3 API (/admin/duty/live) aur Phase-5 panel dono isse reuse karte hain.

    stale=True agar location `updated_at` STALE_AFTER_SECONDS se purani hai
    (ya location hi nahi aayi). Embeddings/koi biometric data NAHI.
    """
    from app.models.nurse import NurseDuty, NurseLiveLocation
    from app.services.face_service import STALE_AFTER_SECONDS

    now = utcnow()
    duties = NurseDuty.objects(is_active=True, check_out=None)
    out = []
    for duty in duties:
        if duty.check_in is None:
            continue  # checked-in hi 'on duty' hai
        loc = NurseLiveLocation.objects(nurse=duty.nurse).first()
        updated_at = loc.updated_at if loc else None
        stale = (
            updated_at is None
            or (now - updated_at).total_seconds() > STALE_AFTER_SECONDS
        )
        nurse_user = duty.nurse
        out.append(
            {
                "nurse_id": str(nurse_user.id),
                "nurse_name": nurse_user.name,
                "phone": nurse_user.phone,
                "duty_id": str(duty.id),
                "patient_id": str(duty.patient.id),
                "ward": duty.ward,
                "checked_in_at": duty.check_in,
                "location": (
                    {"lat": loc.lat, "lng": loc.lng, "accuracy": loc.accuracy}
                    if loc is not None
                    else None
                ),
                "updated_at": updated_at,
                "stale": stale,
            }
        )
    return {"on_duty": out, "count": len(out)}
