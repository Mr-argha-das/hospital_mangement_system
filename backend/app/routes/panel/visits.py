"""Panel visits module: DoctorVisit list (status/q filters + pagination),
admin complete action (ACTIVE -> COMPLETED + completed_at + audit)."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.models.user import User
from app.routes.panel._common import module_guard
from app.services import panel_ops_service as svc

router = APIRouter()


def _redirect(location: str, message: str, category: str = "success") -> Response:
    from fastapi.responses import RedirectResponse

    from app.services.panel_auth import set_flash

    resp = RedirectResponse(location, status_code=302)
    set_flash(resp, message, category)
    return resp


@router.get("/visits")
def visits_page(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", 25))
    except ValueError:
        page, page_size = 1, 25
    status = request.query_params.get("status") or None
    q = request.query_params.get("q") or None
    rows, total = svc.list_visits(status, q, page, page_size)
    for r in rows:
        r["cells"] = [r["started"], r["doctor"], r["patient"], r["status"]]
        r["actions"] = []
        if r["status"] == "ACTIVE":
            r["actions"].append({
                "label": "Complete",
                "url": f"/admin/visits/{r['id']}/complete",
                "method": "POST",
                "confirm": "Visit complete karni hai?",
            })
    return render_panel(
        request, "admin/generic/page.html",
        {
            "title_text": f"Doctor visits ({total})", "count": total,
            "columns": ["Started", "Doctor", "Patient", "Status"],
            "rows": rows, "form": None,
            "filters": {"action": "/admin/visits", "fields": [
                {"name": "status", "label": "Status", "type": "select",
                 "value": status or "", "options": ["ACTIVE", "COMPLETED"]},
                {"name": "q", "label": "Search", "type": "text",
                 "value": q or "", "placeholder": "doctor / patient phone"},
            ]},
            "path": "/admin/visits",
            "page": page, "page_size": page_size, "total": total,
        },
        admin=user,
    )


@router.post("/visits/{visit_id}/complete")
def visit_complete(
    request: Request, visit_id: str, user: User = Depends(module_guard),
):
    svc.complete_visit(user, request, visit_id)   # 409 if already completed
    return _redirect("/admin/visits", "Visit completed")
