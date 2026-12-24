"""Panel ops masters: equipment (CRUD + status workflow, NO hard delete),
medicine (CRUD + HARD delete + audit). Har POST module_guard + CSRF."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.models.user import User
from app.routes.panel._common import module_guard
from app.services import panel_ops_service as svc

router_equipment = APIRouter()
router_medicine = APIRouter()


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


# ================================================================ equipment
@router_equipment.get("/equipment")
def equipment_page(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    page, page_size, status, q = _page_args(request)
    rows, total = svc.list_equipment(status, q, page, page_size)
    for r in rows:
        r["cells"] = [r["name"], r["category"], r["asset_tag"], r["status"],
                      r["location"]]
        r["actions"] = [
            {"label": "Edit", "url": f"/admin/equipment?edit_id={r['id']}"},
        ]
    edit_id = request.query_params.get("edit_id") or ""
    form = {
        "heading": "Edit equipment" if edit_id else "+ New equipment",
        "action": (f"/admin/equipment/{edit_id}/update" if edit_id
                   else "/admin/equipment/create"),
        "submit": "Save",
        "fields": [
            {"name": "name", "label": "Name *", "required": True},
            {"name": "category", "label": "Category",
             "placeholder": "bed / monitor / pump"},
            {"name": "asset_tag", "label": "Asset tag"},
            {"name": "status", "label": "Status", "type": "select",
             "options": ["AVAILABLE", "IN_USE", "MAINTENANCE", "RETIRED"]},
            {"name": "location", "label": "Location"},
        ],
        "values": {},
    }
    if edit_id:
        from app.models.ops import Equipment
        from bson import ObjectId
        from bson.errors import InvalidId

        try:
            e = Equipment.objects(id=ObjectId(edit_id)).first()
        except (InvalidId, TypeError):
            e = None
        if e is None:
            raise HTTPException(status_code=404, detail="Equipment not found")
        form["values"] = {"name": e.name, "category": e.category or "",
                          "asset_tag": e.asset_tag or "", "status": e.status,
                          "location": e.location or ""}
        form["fields"][3]["value"] = e.status
    return render_panel(
        request, "admin/generic/page.html",
        {
            "title_text": f"Equipment ({total})", "count": total,
            "columns": ["Name", "Category", "Asset tag", "Status", "Location"],
            "rows": rows, "form": form,
            "filters": {"action": "/admin/equipment", "fields": [
                {"name": "status", "label": "Status", "type": "select",
                 "value": status or "",
                 "options": ["AVAILABLE", "IN_USE", "MAINTENANCE", "RETIRED"]},
                {"name": "q", "label": "Search", "type": "text",
                 "value": q or "", "placeholder": "name / asset tag"},
            ]},
            "path": "/admin/equipment",
            "page": page, "page_size": page_size, "total": total,
        },
        admin=user,
    )


@router_equipment.get("/equipment/assignments")
def equipment_assignments_page(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    patient_id = request.query_params.get("patient_id") or None
    data = svc.equipment_assignment_page_data(patient_id)
    return render_panel(request, "admin/equipment/assignments.html", data, admin=user)


@router_equipment.post("/equipment/assign")
async def equipment_assign(request: Request, user: User = Depends(module_guard)):
    form = dict(await request.form())
    result = svc.assign_equipment(user, request, form)
    patient_id = str(form.get("patient_id") or "")
    from app.models.patient import PatientProfile

    profile = PatientProfile.objects(id=patient_id).first() if patient_id else None
    expected_setup = f"/admin/patients/{profile.user.id}/setup" if profile else ""
    return_to = str(form.get("return_to") or "")
    if expected_setup and return_to == expected_setup:
        target = expected_setup
    else:
        target = "/admin/equipment/assignments" + (f"?patient_id={patient_id}" if patient_id else "")
    return _redirect(target, result["detail"])


@router_equipment.post("/equipment/assignments/{assignment_id}/return")
def equipment_return(
    request: Request, assignment_id: str, user: User = Depends(module_guard),
):
    svc.return_equipment(user, request, assignment_id)
    patient_id = request.query_params.get("patient_id") or ""
    return _redirect(
        "/admin/equipment/assignments" + (f"?patient_id={patient_id}" if patient_id else ""),
        "Equipment returned",
    )


@router_equipment.post("/equipment/create")
async def equipment_create(request: Request, user: User = Depends(module_guard)):
    form = dict(await request.form())
    svc.create_equipment(user, request, form)
    return _redirect("/admin/equipment", "Equipment created")


@router_equipment.post("/equipment/{equipment_id}/update")
async def equipment_update(
    request: Request, equipment_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    svc.update_equipment(user, request, equipment_id, form)
    return _redirect("/admin/equipment", "Equipment updated")


# ================================================================ medicine
@router_medicine.get("/medicine")
def medicine_page(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    page, page_size, _, q = _page_args(request)
    rows, total = svc.list_medicines(q, page, page_size)
    for r in rows:
        r["cells"] = [r["name"], r["generic"], r["form"], r["strength"],
                      r["manufacturer"], "Yes" if r["is_active"] else "No"]
        r["actions"] = [
            {"label": "Edit", "url": f"/admin/medicine?edit_id={r['id']}"},
            {"label": "Delete", "url": f"/admin/medicine/{r['id']}/delete",
             "method": "POST",
             "confirm": "Medicine permanently delete karni hai?"},
        ]
    edit_id = request.query_params.get("edit_id") or ""
    form = {
        "heading": "Edit medicine" if edit_id else "+ New medicine",
        "action": (f"/admin/medicine/{edit_id}/update" if edit_id
                   else "/admin/medicine/create"),
        "submit": "Save",
        "fields": [
            {"name": "name", "label": "Name *", "required": True},
            {"name": "generic_name", "label": "Generic name"},
            {"name": "form", "label": "Form", "placeholder": "tablet / syrup"},
            {"name": "strength", "label": "Strength"},
            {"name": "manufacturer", "label": "Manufacturer"},
        ],
        "values": {},
    }
    if edit_id:
        from app.models.ops import Medicine
        from bson import ObjectId
        from bson.errors import InvalidId

        try:
            m = Medicine.objects(id=ObjectId(edit_id)).first()
        except (InvalidId, TypeError):
            m = None
        if m is None:
            raise HTTPException(status_code=404, detail="Medicine not found")
        form["values"] = {"name": m.name, "generic_name": m.generic_name or "",
                          "form": m.form or "", "strength": m.strength or "",
                          "manufacturer": m.manufacturer or ""}
    return render_panel(
        request, "admin/generic/page.html",
        {
            "title_text": f"Medicines ({total})", "count": total,
            "columns": ["Name", "Generic", "Form", "Strength", "Manufacturer",
                        "Active"],
            "rows": rows, "form": form,
            "filters": {"action": "/admin/medicine", "fields": [
                {"name": "q", "label": "Search", "type": "text",
                 "value": q or "", "placeholder": "name / generic"},
            ]},
            "path": "/admin/medicine",
            "page": page, "page_size": page_size, "total": total,
        },
        admin=user,
    )


@router_medicine.post("/medicine/create")
async def medicine_create(request: Request, user: User = Depends(module_guard)):
    form = dict(await request.form())
    svc.create_medicine(user, request, form)
    return _redirect("/admin/medicine", "Medicine created")


@router_medicine.post("/medicine/{medicine_id}/update")
async def medicine_update(
    request: Request, medicine_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    svc.update_medicine(user, request, medicine_id, form)
    return _redirect("/admin/medicine", "Medicine updated")


@router_medicine.post("/medicine/{medicine_id}/delete")
def medicine_delete(
    request: Request, medicine_id: str, user: User = Depends(module_guard),
):
    svc.delete_medicine(user, request, medicine_id)   # HARD delete + audit
    return _redirect("/admin/medicine", "Medicine deleted")
