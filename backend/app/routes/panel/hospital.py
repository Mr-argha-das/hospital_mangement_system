"""Panel hospital module: branch list/search + create + edit + activate/deactivate."""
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


@router.get("/hospital")
def hospital_page(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    q = request.query_params.get("q") or None
    rows = svc.list_hospitals(q)
    for r in rows:
        r["actions"] = [
            {"label": "Edit", "url": f"/admin/hospital?edit_id={r['id']}"},
            {
                "label": "Deactivate" if r["is_active"] else "Activate",
                "url": f"/admin/hospital/{r['id']}/toggle",
                "method": "POST",
                "confirm": "Is branch ki active status badalni hai?",
            },
        ]
        r["cells"] = [
            r["name"], r["address"], r["phone"],
            "Active" if r["is_active"] else "Inactive", r["created"],
        ]
    edit_id = request.query_params.get("edit_id") or ""
    form = {
        "heading": "Edit branch" if edit_id else "+ New branch",
        "action": (f"/admin/hospital/{edit_id}/update" if edit_id
                   else "/admin/hospital/create"),
        "submit": "Save",
        "fields": [
            {"name": "name", "label": "Name *", "required": True},
            {"name": "address", "label": "Address", "type": "textarea"},
            {"name": "phone", "label": "Phone", "type": "tel"},
            {"name": "email", "label": "Email", "type": "email"},
        ],
        "values": {},
    }
    if edit_id:
        from bson import ObjectId
        from bson.errors import InvalidId

        from app.models.user import HospitalModel

        try:
            h = HospitalModel.objects(id=ObjectId(edit_id)).first()
        except (InvalidId, TypeError):
            h = None
        if h is None:
            raise HTTPException(status_code=404, detail="Hospital not found")
        form["values"] = {"name": h.name, "address": h.address or "",
                          "phone": h.phone or "", "email": h.email or ""}
    return render_panel(
        request, "admin/generic/page.html",
        {
            "title_text": "Hospital branches", "count": len(rows),
            "columns": ["Name", "Address", "Phone", "Status", "Created"],
            "rows": rows, "form": form,
            "filters": {"action": "/admin/hospital", "fields": [
                {"name": "q", "label": "Search", "type": "text",
                 "value": q or "", "placeholder": "name / phone"},
            ]},
            "path": "/admin/hospital",
        },
        admin=user,
    )


@router.post("/hospital/create")
async def hospital_create(request: Request, user: User = Depends(module_guard)):
    form = dict(await request.form())
    h = svc.create_hospital(user, request, form)
    return _redirect("/admin/hospital", f"Hospital '{h.name}' created")


@router.post("/hospital/{hospital_id}/update")
async def hospital_update(
    request: Request, hospital_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    h = svc.update_hospital(user, request, hospital_id, form)
    return _redirect("/admin/hospital", f"Hospital '{h.name}' updated")


@router.post("/hospital/{hospital_id}/toggle")
def hospital_toggle(
    request: Request, hospital_id: str, user: User = Depends(module_guard),
):
    h = svc.toggle_hospital(user, request, hospital_id)
    return _redirect("/admin/hospital",
                     f"Hospital '{h.name}' is_active={h.is_active}")
