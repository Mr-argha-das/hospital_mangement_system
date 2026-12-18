"""SOS routes (prefix /sos).

Trigger: koi bhi logged-in role. Admin list/ack/resolve: admin (module `sos`)
YA doctor. Legal transitions: OPEN -> ACKNOWLEDGED -> RESOLVED (warna 409).
"""
from fastapi import APIRouter, Depends, HTTPException

from app.core.dependencies import get_current_user
from app.core.permissions import has_permission
from app.models.user import Role, User
from app.schemas.sos import SOSTrigger
from app.services import notification_service as svc

router = APIRouter(prefix="/sos", tags=["sos"])


def _sos_handler(user: User = Depends(get_current_user)) -> User:
    """Admin (permission sos) ya DOCTOR.
    NOTE: param par Depends default zaruri — warna FastAPI use query-param
    samajhta hai (User valid query type nahi)."""
    if user.role == Role.DOCTOR:
        return user
    if user.role == Role.ADMIN and has_permission(user, "sos"):
        return user
    raise HTTPException(status_code=403, detail="SOS handler access required")


@router.post("/trigger", status_code=201)
def trigger(payload: SOSTrigger, user: User = Depends(get_current_user)) -> dict:
    """Lat/lng (ya nurse ki last-known location) + message.
    Rate limit: 3 triggers / user / 10 min -> 429."""
    return svc.sos_trigger(user, payload)


@router.get("/admin/list")
def admin_list(handler: User = Depends(_sos_handler)) -> dict:
    return {"alerts": svc.sos_list()}


@router.post("/admin/{alert_id}/acknowledge")
def acknowledge(alert_id: str, handler: User = Depends(_sos_handler)) -> dict:
    return svc.sos_acknowledge(alert_id)


@router.post("/admin/{alert_id}/resolve")
def resolve(alert_id: str, handler: User = Depends(_sos_handler)) -> dict:
    return svc.sos_resolve(alert_id, handler)
