"""Panel ops CRUD: complaints (status workflow, NO delete), leads (CRUD +
hard delete), equipment (CRUD + status), medicine (CRUD + hard delete).
Har POST module_guard + CSRF (router-level) + audit (service)."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.models.user import User
from app.routes.panel._common import module_guard
from app.services import panel_ops_service as svc

router_complaints = APIRouter()
router_leads = APIRouter()


def _redirect(location: str, message: str, category: str = "success") -> Response:
    from fastapi.responses import RedirectResponse

    from app.services.panel_auth import set_flash

    resp = RedirectResponse(location, status_code=302)
    set_flash(resp, message, category)
    return resp


def _page_args(request: Request) -> tuple[int, int, str, str]:
    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", 25))
    except ValueError:
        page, page_size = 1, 25
    status = request.query_params.get("status") or None
    q = request.query_params.get("q") or None
    return page, page_size, status, q


# ================================================================ complaints
@router_complaints.get("/complaints")
def complaints_page(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    page, page_size, status, q = _page_args(request)
    rows, total = svc.list_complaints(status, q, page, page_size)
    for r in rows:
        r["cells"] = [r["when"], r["filed_by"], r["subject"], r["status"]]
        r["actions"] = []
        for nxt in ("IN_PROGRESS", "RESOLVED", "CLOSED"):
            if r["status"] != nxt:
                r["actions"].append({
                    "label": nxt.replace("_", " ").title(),
                    "url": f"/admin/complaints/{r['id']}/status",
                    "method": "POST", "status": nxt,
                    "confirm": f"Status -> {nxt}?",
                })
    edit_id = request.query_params.get("edit_id") or ""
    form = None
    if edit_id:
        from app.models.ops import Complaint
        from bson import ObjectId
        from bson.errors import InvalidId

        try:
            c = Complaint.objects(id=ObjectId(edit_id)).first()
        except (InvalidId, TypeError):
            c = None
        if c is None:
            raise HTTPException(status_code=404, detail="Complaint not found")
        form = {
            "heading": "Edit complaint",
            "action": f"/admin/complaints/{edit_id}/update",
            "submit": "Save",
            "fields": [
                {"name": "subject", "label": "Subject", "required": True,
                 "value": c.subject},
                {"name": "description", "label": "Description",
                 "type": "textarea", "value": c.description or ""},
            ],
            "values": {},
        }
    return render_panel(
        request, "admin/generic/page.html",
        {
            "title_text": f"Complaints ({total})", "count": total,
            "columns": ["Filed at", "Filed by", "Subject", "Status"],
            "rows": rows, "form": form,
            "filters": {"action": "/admin/complaints", "fields": [
                {"name": "status", "label": "Status", "type": "select",
                 "value": status or "",
                 "options": ["OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED"]},
                {"name": "q", "label": "Search", "type": "text",
                 "value": q or "", "placeholder": "subject / phone"},
            ]},
            "path": "/admin/complaints",
            "page": page, "page_size": page_size, "total": total,
        },
        admin=user,
    )


@router_complaints.post("/complaints/{complaint_id}/status")
async def complaint_status(
    request: Request, complaint_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    status = str(form.get("status") or "")
    svc.set_complaint_status(user, request, complaint_id, status)
    return _redirect("/admin/complaints", f"Complaint -> {status}")


@router_complaints.post("/complaints/{complaint_id}/update")
async def complaint_update(
    request: Request, complaint_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    svc.update_complaint(user, request, complaint_id, form)
    return _redirect("/admin/complaints", "Complaint updated")


# ================================================================ leads
@router_leads.get("/leads")
def leads_page(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    page, page_size, status, q = _page_args(request)
    rows, total = svc.list_leads(status, q, page, page_size)
    for r in rows:
        r["cells"] = [r["name"], r["phone"], r["source"], r["status"], r["notes"]]
        r["actions"] = [
            {"label": "Edit", "url": f"/admin/leads?edit_id={r['id']}"},
            {"label": "Delete", "url": f"/admin/leads/{r['id']}/delete",
             "method": "POST", "confirm": "Lead permanently delete karni hai?"},
        ]
    edit_id = request.query_params.get("edit_id") or ""
    form = {
        "heading": "Edit lead" if edit_id else "+ New lead",
        "action": (f"/admin/leads/{edit_id}/update" if edit_id
                   else "/admin/leads/create"),
        "submit": "Save",
        "fields": [
            {"name": "name", "label": "Name *", "required": True},
            {"name": "phone", "label": "Phone", "type": "tel"},
            {"name": "source", "label": "Source",
             "placeholder": "walk-in / referral / web"},
            {"name": "status", "label": "Status", "type": "select",
             "options": ["NEW", "CONTACTED", "CONVERTED", "LOST"]},
            {"name": "notes", "label": "Notes", "type": "textarea"},
        ],
        "values": {},
    }
    if edit_id:
        from app.models.ops import Lead
        from bson import ObjectId
        from bson.errors import InvalidId

        try:
            lead = Lead.objects(id=ObjectId(edit_id)).first()
        except (InvalidId, TypeError):
            lead = None
        if lead is None:
            raise HTTPException(status_code=404, detail="Lead not found")
        form["values"] = {"name": lead.name, "phone": lead.phone or "",
                          "source": lead.source or "", "status": lead.status,
                          "notes": lead.notes or ""}
        form["fields"][3]["value"] = lead.status
    return render_panel(
        request, "admin/generic/page.html",
        {
            "title_text": f"Leads ({total})", "count": total,
            "columns": ["Name", "Phone", "Source", "Status", "Notes"],
            "rows": rows, "form": form,
            "filters": {"action": "/admin/leads", "fields": [
                {"name": "status", "label": "Status", "type": "select",
                 "value": status or "",
                 "options": ["NEW", "CONTACTED", "CONVERTED", "LOST"]},
                {"name": "q", "label": "Search", "type": "text",
                 "value": q or "", "placeholder": "name / phone"},
            ]},
            "path": "/admin/leads",
            "page": page, "page_size": page_size, "total": total,
        },
        admin=user,
    )


@router_leads.post("/leads/create")
async def lead_create(request: Request, user: User = Depends(module_guard)):
    form = dict(await request.form())
    svc.create_lead(user, request, form)
    return _redirect("/admin/leads", "Lead created")


@router_leads.post("/leads/{lead_id}/update")
async def lead_update(
    request: Request, lead_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    svc.update_lead(user, request, lead_id, form)
    return _redirect("/admin/leads", "Lead updated")


@router_leads.post("/leads/{lead_id}/delete")
def lead_delete(
    request: Request, lead_id: str, user: User = Depends(module_guard),
):
    svc.delete_lead(user, request, lead_id)   # HARD delete + audit
    return _redirect("/admin/leads", "Lead deleted")
