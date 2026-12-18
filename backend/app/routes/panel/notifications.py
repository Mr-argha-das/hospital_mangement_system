"""Panel notifications: compose/broadcast (all | role | user phone) +
recent history (Notification rows, paginated)."""
from fastapi import APIRouter, Depends, Request, Response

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


@router.get("/notifications")
def notifications_page(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", 25))
    except ValueError:
        page, page_size = 1, 25
    rows, total = svc.list_notifications(page, page_size)
    for r in rows:
        r["cells"] = [r["when"], r["user"], r["title"], r["body"]]
        r["actions"] = []
    form = {
        "heading": "Compose broadcast (in-app + FCM push)",
        "action": "/admin/notifications/broadcast",
        "submit": "Send",
        "fields": [
            {"name": "title", "label": "Title *", "required": True},
            {"name": "body", "label": "Body *", "type": "textarea",
             "required": True},
            {"name": "target", "label": "Target", "type": "select",
             "options": ["all", "role", "user"]},
            {"name": "role", "label": "Role (jab target=role)",
             "type": "select",
             "options": ["NURSE", "DOCTOR", "PATIENT", "RELATIVE", "STAFF"]},
            {"name": "phone", "label": "Phone (jab target=user)",
             "type": "tel"},
        ],
        "values": {},
    }
    return render_panel(
        request, "admin/generic/page.html",
        {
            "title_text": f"Notifications ({total})", "count": total,
            "columns": ["When", "To", "Title", "Body"],
            "rows": rows, "form": form, "filters": None,
            "path": "/admin/notifications",
            "page": page, "page_size": page_size, "total": total,
        },
        admin=user,
    )


@router.post("/notifications/broadcast")
async def notifications_broadcast(
    request: Request, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    result = svc.compose_broadcast(user, request, form)
    targets = result.get("targets", 0)
    return _redirect("/admin/notifications", f"Broadcast sent to {targets} users")
