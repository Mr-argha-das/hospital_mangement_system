"""Notification routes (prefix /notification).

Token upsert (ek user = bahut se devices), paginated my-list, read/read-all,
admin broadcast (module `notifications`) — batches of 500 + invalid token delete.
"""
from fastapi import APIRouter, Depends, Query

from app.core.dependencies import get_current_user, require_permission
from app.models.user import User
from app.schemas.notification import BroadcastIn, TokenRegister
from app.services import notification_service as svc

router = APIRouter(prefix="/notification", tags=["notification"])


@router.post("/token")
def register_token(
    payload: TokenRegister, user: User = Depends(get_current_user)
) -> dict:
    """Register/refresh FCM token (upsert — token naye user par shift ho sakta hai)."""
    return svc.register_token(user, payload.token, payload.platform)


@router.get("/my")
def my_notifications(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
) -> dict:
    return svc.my_notifications(user, page, page_size)


@router.post("/read-all")
def read_all(user: User = Depends(get_current_user)) -> dict:
    return svc.mark_all_read(user)


@router.post("/{notification_id}/read")
def read_one(notification_id: str, user: User = Depends(get_current_user)) -> dict:
    """Sirf apni notification (doosri ki -> 404)."""
    return svc.mark_read(user, notification_id)


@router.post("/admin/broadcast", status_code=201)
def broadcast(
    payload: BroadcastIn,
    admin: User = Depends(require_permission("notifications")),
) -> dict:
    """Target: roles[] ya user_ids[] (dono khali = sabhi active users).
    FCM batches of 500; invalid tokens delete."""
    return svc.broadcast(payload)
