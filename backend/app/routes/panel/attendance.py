"""Panel attendance module: monthly grid + punches (GPS/face) + manual
correction + live duty map (Leaflet, 30s auto-refresh)."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.models.user import User
from app.routes.panel._common import module_guard
from app.services import panel_attendance_service as svc

router = APIRouter()


def _flash_redirect(location: str, message: str) -> RedirectResponse:
    from app.services.panel_auth import set_flash

    resp = RedirectResponse(location, status_code=302)
    set_flash(resp, message, "success")
    return resp


@router.get("/attendance")
def attendance_page(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    nurse_id = request.query_params.get("nurse_id") or ""
    month = request.query_params.get("month") or None

    nurse = None
    grid = None
    punch_rows = []
    if nurse_id:
        from bson import ObjectId
        from bson.errors import InvalidId

        try:
            nurse = User.objects(id=ObjectId(nurse_id), role="NURSE").first()
        except (InvalidId, TypeError):
            nurse = None
        if nurse is None:
            raise HTTPException(status_code=404, detail="Nurse not found")
        grid = svc.month_grid(nurse, month)
        punch_rows = svc.punches(nurse, month)
        month = grid["month_str"]
        monthly_worked_minutes = sum(row["worked_minutes"] or 0 for row in punch_rows)
    else:
        monthly_worked_minutes = 0

    ctx = {
        "nurses": svc.nurse_choices(),
        "nurse": nurse,
        "grid": grid,
        "punch_rows": punch_rows,
        "monthly_worked_minutes": monthly_worked_minutes,
        "monthly_worked_label": svc.worked_time_label(monthly_worked_minutes),
        "month": month or "",
    }
    return render_panel(request, "admin/attendance/grid.html", ctx, admin=user)


@router.post("/attendance/correct")
async def attendance_correct(request: Request, user: User = Depends(module_guard)):
    form = dict(await request.form())
    result = svc.correct(user, request, form)
    nurse_id = form.get("nurse_id", "")
    month = (form.get("date") or "")[:7]
    loc = f"/admin/attendance?nurse_id={nurse_id}&month={month}" if nurse_id else "/admin/attendance"
    return _flash_redirect(loc, result["detail"])


@router.get("/attendance/live-map")
def live_map_page(request: Request, user: User = Depends(module_guard)):
    """Leaflet + OSM — koi API key nahi, tiles CSP allow-listed."""
    from app.services.panel_render import render_panel

    return render_panel(request, "admin/attendance/map.html", {}, admin=user)


@router.get("/attendance/live-data")
def live_data(user: User = Depends(module_guard)) -> dict:
    """Same data as /admin/duty/live (shared service) — cookie-auth JSON."""
    from app.services.attendance_service import get_on_duty_locations

    return get_on_duty_locations()
