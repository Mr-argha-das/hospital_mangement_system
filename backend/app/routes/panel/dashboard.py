"""Panel dashboard — ops overview (spec: greeting + KPIs + trend + duty
split + live map + needs attention + activity + quick actions).

Har value real query se (panel_dashboard_service). Restricted admin jiska
dashboard allowed nahi ho -> first_allowed_admin_path par redirect.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.config import settings
from app.core.permissions import has_permission
from app.models.nurse import NurseAttendance, NurseProfile
from app.models.ops import SOSAlert
from app.models.user import Role, User
from app.services import panel_dashboard_service as dash
from app.services.panel_render import panel_user_from_request, render_panel
from app.services.permission_map import first_allowed_admin_path

router = APIRouter()


def _guard_dashboard(user: User) -> None:
    """Dashboard module allowed nahi -> first allowed path (ya 403)."""
    if has_permission(user, "dashboard"):
        return
    target = first_allowed_admin_path(user)
    if target and target != "/admin":
        raise HTTPException(status_code=302, headers={"Location": target})
    raise HTTPException(status_code=403, detail="Dashboard is not allowed for your account")


@router.get("/")
def dashboard(request: Request, range: str = Query("today")):
    user = panel_user_from_request(request)
    if user is None:
        raise HTTPException(status_code=302, headers={"Location": "/admin/login"})
    _guard_dashboard(user)

    rng = dash.parse_range(range)
    active_nurses = User.objects(role=Role.NURSE, is_active=True).count()
    present_today = NurseAttendance.objects(
        date=rng["today0"].date(), punch_in_at__ne=None
    ).count()

    ctx = {
        "greeting": dash.greeting(user.name or user.phone),
        "today_label": datetime.utcnow().strftime("%A, %d %B %Y"),
        "range": {"key": rng["key"], "days": rng["days"]},
        "kpis": dash.kpi_cards(user, rng, settings.ADMIN_SHOW_BILLING),
        "trend": dash.attendance_series(rng, active_nurses),
        "shifts": dash.shift_split(),
        "attention": dash.needs_attention(user, active_nurses, present_today),
        "activity": dash.activity_feed(),
        "quick_actions": dash.quick_actions(user),
        "map_payload": dash.live_map_payload(user),
        "counts": {  # legacy keys (koi template ab use nahi karta, tests ke liye)
            "active_nurses": active_nurses,
            "pending_approvals": NurseProfile.objects(verification_status="PENDING").count(),
            "patients": User.objects(role=Role.PATIENT, is_active=True).count(),
            "attendance_today": present_today,
            "open_sos": SOSAlert.objects(status="OPEN").count(),
        },
    }
    return render_panel(request, "admin/dashboard.html", ctx, admin=user)
