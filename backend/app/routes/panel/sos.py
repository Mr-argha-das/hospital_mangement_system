"""Panel SOS module: live list (auto-refresh) + acknowledge + resolve
with mandatory note. Legal transitions Phase-4 notification_service se."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.models.user import User
from app.routes.panel._common import module_guard
from app.services import panel_content_service as svc

router = APIRouter()


def _redirect(location: str, message: str, category: str = "success") -> Response:
    from fastapi.responses import RedirectResponse

    from app.services.panel_auth import set_flash

    resp = RedirectResponse(location, status_code=302)
    set_flash(resp, message, category)
    return resp


@router.get("/sos")
def sos_page(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", 25))
    except ValueError:
        page, page_size = 1, 25
    status = request.query_params.get("status") or None
    rows, total = svc.list_sos(status, page, page_size)
    for r in rows:
        # cell dict = template mein <a> banega (autoescape ke saath) — raw HTML nahi
        location = ({"href": r["map_url"], "label": "map"}
                    if r["map_url"] else "—")
        r["cells"] = [r["when"], r["user"], r["patient"], r["message"],
                      r["status"], location]
        r["actions"] = []
        if r["status"] == "OPEN":
            r["actions"].append({
                "label": "Acknowledge",
                "url": f"/admin/sos/{r['id']}/acknowledge",
                "method": "POST",
                "confirm": "SOS acknowledge karein?",
            })
        elif r["status"] == "ACKNOWLEDGED":
            r["actions"].append({
                "label": "Resolve…",
                "url": f"/admin/sos?resolve_id={r['id']}",
            })
        if r["note"]:
            r["note_cell"] = r["note"]
    resolve_id = request.query_params.get("resolve_id") or ""
    form = None
    if resolve_id:
        form = {
            "heading": "Resolve SOS (note zaruri hai)",
            "action": f"/admin/sos/{resolve_id}/resolve",
            "submit": "Resolve",
            "fields": [{"name": "note", "label": "Resolution note *",
                        "type": "textarea", "required": True}],
            "values": {},
        }
    return render_panel(
        request, "admin/generic/page.html",
        {
            "title_text": f"SOS ({total})", "count": total,
            "columns": ["When", "Alerted by", "Patient", "Message",
                        "Status", "Location"],
            "rows": rows, "form": form, "refresh": 30,
            "filters": {"action": "/admin/sos", "fields": [
                {"name": "status", "label": "Status", "type": "select",
                 "value": status or "",
                 "options": ["OPEN", "ACKNOWLEDGED", "RESOLVED"]},
            ]},
            "path": "/admin/sos",
            "page": page, "page_size": page_size, "total": total,
        },
        admin=user,
    )


@router.post("/sos/{alert_id}/acknowledge")
def sos_ack(
    request: Request, alert_id: str, user: User = Depends(module_guard),
):
    svc.sos_acknowledge(user, request, alert_id)
    return _redirect("/admin/sos", "SOS acknowledged")


@router.post("/sos/{alert_id}/resolve")
async def sos_res(
    request: Request, alert_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    note = str(form.get("note") or "")
    if not note.strip():
        # spec: resolve-with-note — blank par wapas form par bhejo
        resp = _redirect(f"/admin/sos?resolve_id={alert_id}",
                         "Note zaruri hai", "error")
        return resp
    svc.sos_resolve(user, request, alert_id, note)
    return _redirect("/admin/sos", "SOS resolved")
