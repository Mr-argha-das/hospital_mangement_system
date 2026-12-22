"""Panel patients module: list/search/create/edit/toggle + assign nurse (duty)
+ assign doctor (DoctorVisit link)."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.models.user import User
from app.routes.panel._common import module_guard
from app.services import panel_people_service as svc
from app.services import panel_nurse_service as nurse_svc

router = APIRouter()


def _redirect(location: str, message: str) -> RedirectResponse:
    from app.services.panel_auth import set_flash

    resp = RedirectResponse(location, status_code=302)
    set_flash(resp, message, "success")
    return resp


@router.get("/patients")
def patients_list(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", svc.PAGE_SIZE_DEFAULT))
    except ValueError:
        page, page_size = 1, svc.PAGE_SIZE_DEFAULT
    q = request.query_params.get("q") or None
    status = request.query_params.get("status") or None
    archived = request.query_params.get("archived") == "1"
    if status is not None and status not in ("OPEN", "CLOSED", "BLOCKED"):
        raise HTTPException(status_code=400, detail="Invalid status filter")
    rows, total = svc.list_patients(q, page, page_size, status=status, archived=archived)
    return render_panel(
        request, "admin/people/list.html",
        {
            "title": "Patients",
            "columns": [
                ("name", "Name"), ("phone", "Phone"), ("age", "Age"),
                ("gender", "Gender"), ("status", "Status"),
                ("service_start", "Service start"),
                ("service_end", "Service end (derived)"),
                ("created", "Joined"),
            ],
            "rows": rows, "total": total, "page": page, "page_size": page_size,
            "path": "/admin/patients",
            "q": q or "",
            "create_kind": "patient",
            "status_filter": status,
            "archived_view": archived,
            "status_counts": svc.patient_status_counts(q),
        },
        admin=user,
    )


@router.post("/patients/create")
async def patient_create(request: Request, user: User = Depends(module_guard)):
    form = dict(await request.form())
    result = svc.create_patient(user, request, form)
    return _redirect("/admin/patients", result["detail"])


@router.get("/patients/{patient_id}")
def patient_detail(request: Request, patient_id: str, user: User = Depends(module_guard)):
    from app.models.doctor import DoctorVisit
    from app.models.nurse import NurseDuty
    from app.services.panel_render import render_panel

    profile = svc._patient_profile_or_404(patient_id)
    duties = [
        {
            "nurse": d.nurse.name or d.nurse.phone,
            "shift": d.shift, "care_role": d.care_role,
            "price": (d.price_perday or 0) / 100,
            "active": d.is_active,
        }
        for d in NurseDuty.objects(patient=profile).order_by("-created_at").limit(20)
    ]
    visits = [
        {
            "doctor": v.doctor.name or v.doctor.phone,
            "status": v.status, "started": v.started_at,
        }
        for v in DoctorVisit.objects(patient=profile).order_by("-started_at").limit(20)
    ]
    nurses = nurse_svc.list_nurses(None, "APPROVED", 1, 500)[0]
    from app.models.doctor import DoctorProfile

    doctors = [
        {"id": str(d.user.id), "label": f"{d.user.name or 'Dr'} — {d.user.phone}"}
        for d in DoctorProfile.objects().order_by("created_at").limit(500)
    ]
    from app.services import panel_ops_service as ops_svc
    equipment_rows = [
        [
            row["equipment"], row["asset_tag"],
            f"₹{row['rate']:.2f} / {'month' if row['billing_basis'] == 'MONTH' else 'day'}",
            row["start_date"].strftime("%Y-%m-%d") if row["start_date"] else "—",
            row["end_date"].strftime("%Y-%m-%d") if row["end_date"] else "—",
            f"₹{row['total_amount']:.2f}",
            row["assigned_at"].strftime("%Y-%m-%d %H:%M") if row["assigned_at"] else "—",
            row["returned_at"].strftime("%Y-%m-%d %H:%M") if row["returned_at"] else "—",
            row["status"],
        ]
        for row in ops_svc.equipment_assignments_for_patient(profile)
    ]
    ctx = {
        "equipment_rows": equipment_rows,
        "today": date.today(),
        "profile": profile,
        "owner": profile.user,
        "duties": duties,
        "duty_rows": [
            [d["nurse"], d["shift"], d["care_role"], d["price"],
             "Yes" if d["active"] else "No"] for d in duties
        ],
        "visits": visits,
        "visit_rows": [
            [v["doctor"], v["status"],
             v["started"].strftime("%Y-%m-%d %H:%M") if v["started"] else "—"]
            for v in visits
        ],
        "nurses": nurses,
        "doctors": doctors,
    }
    return render_panel(request, "admin/people/patient_detail.html", ctx, admin=user)


@router.post("/patients/{patient_id}/update")
async def patient_update(
    request: Request, patient_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    result = svc.update_patient(user, request, patient_id, form)
    return _redirect(f"/admin/patients/{patient_id}", result["detail"])


@router.post("/patients/{patient_id}/toggle")
async def patient_toggle(
    request: Request, patient_id: str, user: User = Depends(module_guard),
):
    result = svc.toggle_patient(user, request, patient_id)
    form = dict(await request.form())
    return_to = str(form.get("return_to") or "")
    target = return_to if return_to.startswith("/admin/") else f"/admin/patients/{patient_id}"
    return _redirect(target, result["detail"])


@router.post("/patients/{patient_id}/status")
async def patient_status_set(
    request: Request, patient_id: str, user: User = Depends(module_guard),
):
    """Tri-state status change — list row aur detail dono se; return_to
    validated (sirf /admin/ paths) taaki open redirect na bane."""
    form = dict(await request.form())
    status = str(form.get("status") or "").strip().upper()
    result = svc.set_patient_status(user, request, patient_id, status)
    return_to = str(form.get("return_to") or "")
    target = return_to if return_to.startswith("/admin/") else "/admin/patients"
    return _redirect(target, result["detail"])


@router.post("/patients/{patient_id}/assign-nurse")
async def patient_assign_nurse(
    request: Request, patient_id: str, user: User = Depends(module_guard),
):
    """Nurse assign = duty create — group (b) wali service reuse (module=patients)."""
    form = dict(await request.form())
    # panel URL User id par hai; assign_duty PatientProfile id expect karta hai
    profile = svc._patient_profile_or_404(patient_id)
    form["patient_id"] = str(profile.id)
    nurse_id = str(form.pop("nurse_id", "")).strip()
    if not nurse_id:
        raise HTTPException(status_code=400, detail="Select a nurse")
    nurse_svc.assign_duty(user, request, nurse_id, form, module="patients")
    return _redirect(f"/admin/patients/{patient_id}", "Nurse assigned (duty created)")


@router.post("/patients/{patient_id}/assign-doctor")
async def patient_assign_doctor(
    request: Request, patient_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    result = svc.assign_doctor(user, request, patient_id, form)
    return _redirect(f"/admin/patients/{patient_id}", result["detail"])
