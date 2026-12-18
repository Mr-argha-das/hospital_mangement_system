"""Panel dashboard: counts (efficient — 6 count queries + 1 recent events query)
+ last 10 audit events. Restricted admin jiska dashboard allowed nahi ho ->
first_allowed_admin_path par redirect."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.permissions import has_permission
from app.models.audit import AdminAuditLog
from app.models.money import PatientBill
from app.models.nurse import NurseAttendance, NurseProfile
from app.models.ops import SOSAlert
from app.models.user import Role, User
from app.services.panel_render import panel_user_from_request, render_panel
from app.services.permission_map import first_allowed_admin_path

router = APIRouter()


def _today() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _guard_dashboard(user: User) -> None:
    """Dashboard module allowed nahi -> first allowed path (ya 403)."""
    if has_permission(user, "dashboard"):
        return
    target = first_allowed_admin_path(user)
    if target and target != "/admin":
        raise HTTPException(status_code=302, headers={"Location": target})
    raise HTTPException(status_code=403, detail="Dashboard is not allowed for your account")


@router.get("/")
def dashboard(request: Request):
    user = panel_user_from_request(request)
    if user is None:
        raise HTTPException(status_code=302, headers={"Location": "/admin/login"})
    _guard_dashboard(user)

    start = _today().replace(hour=0, minute=0, second=0, microsecond=0)

    # counts — har ek ek count query (bounded, index-backed)
    counts = {
        "active_nurses": User.objects(role=Role.NURSE, is_active=True).count(),
        "pending_approvals": NurseProfile.objects(verification_status="PENDING").count(),
        "patients": User.objects(role=Role.PATIENT, is_active=True).count(),
        "attendance_today": NurseAttendance.objects(date__gte=start.date(), punch_in_at__ne=None).count(),
        "open_sos": SOSAlert.objects(status="OPEN").count(),
        "unpaid_bills": PatientBill.objects(status="UNPAID").count(),
    }
    events = [
        {
            "admin": a.admin.name or a.admin.phone,
            "action": a.action,
            "module": a.module,
            "summary": a.summary,
            "created_at": a.created_at,
        }
        for a in AdminAuditLog.objects().order_by("-created_at").limit(10)
    ]
    event_rows = [
        [
            e["created_at"].strftime("%Y-%m-%d %H:%M") if e["created_at"] else "",
            e["admin"], e["action"], e["module"], e["summary"],
        ]
        for e in events
    ]
    return render_panel(
        request,
        "admin/dashboard.html",
        {"counts": counts, "event_rows": event_rows},
        admin=user,
    )
