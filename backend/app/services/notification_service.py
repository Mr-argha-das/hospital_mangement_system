"""Notification service: in-app rows + FCM fanout + SOS trigger + broadcast.

- In-app: Notification documents (paginated GET /notification/my).
- FCM: fcm_service (dev mein no-op). Invalid tokens delete.
- SOS rate limit: 3 triggers / user / 10 minute.
"""
import logging
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from app.models.nurse import NurseDuty, NurseLiveLocation
from app.models.ops import FCMToken, Notification, SOSAlert
from app.models.patient import PatientProfile, RelativeAccess
from app.models.user import User
from app.services import fcm_service

logger = logging.getLogger("wecare.notify")

SOS_RATE_LIMIT = 3
SOS_RATE_WINDOW_SECONDS = 600  # 10 minute


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------- in-app
def create_notifications(users: list[User], title: str, body: str, data: dict | None = None) -> int:
    count = 0
    for u in users:
        Notification(user=u, title=title, body=body, data=data or {}).save()
        count += 1
    return count


def fanout(users: list[User], title: str, body: str, data: dict | None = None) -> dict:
    """In-app rows + FCM push (invalid tokens delete)."""
    created = create_notifications(users, title, body, data)
    user_ids = [u.id for u in users]
    tokens = list(FCMToken.objects(user__in=user_ids))
    invalid = fcm_service.send_to_tokens(
        [t.token for t in tokens], title, body, data=data
    )
    removed = 0
    if invalid:
        removed = FCMToken.objects(token__in=invalid).delete()
    return {"notifications": created, "tokens": len(tokens), "invalid_removed": removed}


# ---------------------------------------------------------------- SOS
def _sos_targets(patient: PatientProfile | None) -> list[User]:
    """Saare active ADMIN + (patient diya ho to uski duty nurse aur visiting doctors)."""
    targets: dict[str, User] = {}
    for admin in User.objects(role="ADMIN", is_active=True):
        targets[str(admin.id)] = admin
    if patient is not None:
        for duty in NurseDuty.objects(patient=patient, is_active=True):
            targets[str(duty.nurse.id)] = duty.nurse
        from app.models.doctor import DoctorVisit

        for visit in DoctorVisit.objects(patient=patient):
            targets[str(visit.doctor.id)] = visit.doctor
    return list(targets.values())


def sos_trigger(user: User, payload) -> dict:
    """Rate limit 3/10min -> location fallback -> alert create ->
    admins + relevant nurse/doctor ko notification + FCM."""
    window_start = utcnow() - timedelta(seconds=SOS_RATE_WINDOW_SECONDS)
    recent = SOSAlert.objects(user=user, created_at__gte=window_start).count()
    if recent >= SOS_RATE_LIMIT:
        raise HTTPException(
            status_code=429,
            detail="Bahut zyada SOS — 10 minute baad try karein",
        )

    lat, lng = payload.latitude, payload.longitude
    if lat is None or lng is None:
        # last known location (sirf nurse ke paas hoti hai)
        loc = NurseLiveLocation.objects(nurse=user).first()
        if loc is not None:
            lat, lng = loc.lat, loc.lng
    if lat is None or lng is None:
        raise HTTPException(
            status_code=422, detail="Location share karein (GPS on karke SOS karein)"
        )

    patient = None
    if payload.patient_id:
        patient = PatientProfile.objects(id=payload.patient_id).first()
        if patient is None:
            raise HTTPException(status_code=404, detail="Patient not found")

    alert = SOSAlert(
        user=user,
        patient=patient,
        latitude=lat,
        longitude=lng,
        message=payload.message,
        status="OPEN",
    ).save()

    targets = _sos_targets(patient)
    title = "SOS Alert"
    body = payload.message or f"{user.name or user.phone} ne SOS trigger kiya"
    result = fanout(
        targets,
        title,
        body,
        data={"sos_id": str(alert.id), "lat": str(lat), "lng": str(lng)},
    )
    return {"detail": "SOS triggered", "alert_id": str(alert.id), **result}


def sos_list() -> list[dict]:
    alerts = SOSAlert.objects().order_by("-created_at").limit(200)
    return [
        {
            "id": str(a.id),
            "user_id": str(a.user.id),
            "user_name": a.user.name,
            "patient_id": str(a.patient.id) if a.patient else None,
            "latitude": a.latitude,
            "longitude": a.longitude,
            "message": a.message,
            "status": a.status,
            "resolved_by": str(a.resolved_by.id) if a.resolved_by else None,
            "resolved_at": a.resolved_at,
            "created_at": a.created_at,
        }
        for a in alerts
    ]


def _get_alert(alert_id: str) -> SOSAlert:
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        alert = SOSAlert.objects(id=ObjectId(alert_id)).first()
    except (InvalidId, TypeError):
        alert = None
    if alert is None:
        raise HTTPException(status_code=404, detail="SOS alert not found")
    return alert


def sos_acknowledge(alert_id: str) -> dict:
    """Legal transition: OPEN -> ACKNOWLEDGED ONLY (warna 409)."""
    alert = _get_alert(alert_id)
    if alert.status != "OPEN":
        raise HTTPException(
            status_code=409,
            detail=f"Cannot acknowledge from status {alert.status}",
        )
    alert.status = "ACKNOWLEDGED"
    alert.save()
    return {"detail": "SOS acknowledged", "status": alert.status}


def sos_resolve(alert_id: str, resolver: User) -> dict:
    """Legal transition: ACKNOWLEDGED -> RESOLVED ONLY (warna 409)."""
    alert = _get_alert(alert_id)
    if alert.status != "ACKNOWLEDGED":
        raise HTTPException(
            status_code=409,
            detail=f"Cannot resolve from status {alert.status} (pehle acknowledge karein)",
        )
    alert.status = "RESOLVED"
    alert.resolved_by = resolver
    alert.resolved_at = utcnow()
    alert.save()
    return {"detail": "SOS resolved", "status": alert.status}


# ---------------------------------------------------------------- notification endpoints
def register_token(user: User, token: str, platform: str | None) -> dict:
    """Upsert — ek device = ek token; token doosre user par aaye to uspar shift."""
    row = FCMToken.objects(token=token).first()
    if row is None:
        row = FCMToken(user=user, token=token, platform=platform)
    else:
        row.user = user
        row.platform = platform
    row.updated_at = utcnow()
    row.save()
    return {"detail": "Token registered"}


def my_notifications(user: User, page: int, page_size: int) -> dict:
    qs = Notification.objects(user=user).order_by("-created_at")
    total = qs.count()
    items = qs.skip((page - 1) * page_size).limit(page_size)
    return {
        "items": [
            {
                "id": str(n.id),
                "title": n.title,
                "body": n.body,
                "data": n.data,
                "is_read": n.is_read,
                "created_at": n.created_at,
            }
            for n in items
        ],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


def mark_read(user: User, notification_id: str) -> dict:
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        row = Notification.objects(id=ObjectId(notification_id), user=user).first()
    except (InvalidId, TypeError):
        row = None
    if row is None:
        raise HTTPException(status_code=404, detail="Notification not found")  # own hi
    row.is_read = True
    row.save()
    return {"detail": "Marked read"}


def mark_all_read(user: User) -> dict:
    count = Notification.objects(user=user, is_read=False).update(set__is_read=True)
    return {"detail": f"{count} marked read"}


def broadcast(payload) -> dict:
    """Target: user_ids, warna roles, warna SABHI active users.
    In-app rows + FCM batches (500) + invalid tokens delete."""
    if payload.user_ids:
        users = list(User.objects(id__in=payload.user_ids, is_active=True))
    elif payload.roles:
        users = list(User.objects(role__in=payload.roles, is_active=True))
    else:
        users = list(User.objects(is_active=True))
    if not users:
        raise HTTPException(status_code=400, detail="Koi target user nahi mila")

    result = fanout(users, payload.title, payload.body, data=payload.data)
    return {"detail": "Broadcast sent", "targets": len(users), **result}
