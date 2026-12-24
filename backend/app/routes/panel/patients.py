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
    return _redirect(f"/admin/patients/{result['user_id']}/setup", result["detail"])


@router.get("/patients/{patient_id}/setup")
def patient_setup(
    request: Request, patient_id: str, user: User = Depends(module_guard),
):
    """Optional quick setup shown immediately after an admin creates a patient."""
    from app.models.nurse import CARE_ROLES, NurseDuty, SHIFTS
    from app.services import panel_ops_service as ops_svc
    from app.services.panel_render import render_panel

    profile = svc._patient_profile_or_404(patient_id)
    equipment = ops_svc.equipment_assignment_page_data(str(profile.id))
    active_duties = list(NurseDuty.objects(patient=profile, is_active=True))
    active_equipment = any(row["active"] for row in equipment["rows"])
    return render_panel(
        request,
        "admin/people/patient_setup.html",
        {
            "patient": profile,
            "owner": profile.user,
            "nurses": nurse_svc.list_nurses(None, "APPROVED", 1, 500)[0],
            "care_roles": CARE_ROLES,
            "shifts": SHIFTS,
            "available_equipment": equipment["available_equipment"],
            "active_duties": active_duties,
            "active_equipment": active_equipment,
            "today": equipment["today"],
        },
        admin=user,
    )


@router.get("/patients/{patient_id}")
def patient_detail(
    request: Request, patient_id: str, view: bool = False,
    user: User = Depends(module_guard),
):
    from app.models.doctor import DoctorVisit
    from app.models.nurse import NurseDuty, NurseVisit
    from app.models.patient import PatientDailyNote, PatientMedication, PatientVitals
    from app.services.panel_render import render_panel

    profile = svc._patient_profile_or_404(patient_id)
    duties = [
        {
            "nurse": d.nurse.name or "Nurse",
            "phone": d.nurse.phone,
            "shift": d.shift or "—",
            "care_role": d.care_role or "—",
            "price": (d.price_perday or 0) / 100,
            "active": d.is_active,
            "start": d.duty_start,
            "end": d.duty_end,
            "check_in": d.check_in,
            "check_out": d.check_out,
        }
        for d in NurseDuty.objects(patient=profile).order_by("-created_at")
    ]
    visits = [
        {
            "doctor": v.doctor.name or "Dr",
            "phone": v.doctor.phone,
            "status": v.status,
            "started": v.started_at,
            "completed": v.completed_at,
            "notes": v.notes or "—",
        }
        for v in DoctorVisit.objects(patient=profile).order_by("-started_at")
    ]
    nurse_visits = [
        {
            "nurse": v.nurse.name or "Nurse",
            "phone": v.nurse.phone,
            "status": v.status,
            "started": v.started_at or v.date,
            "completed": v.completed_at,
            "note": v.note or "—",
        }
        for v in NurseVisit.objects(patient=profile).order_by("-started_at")
    ]
    medications = [
        {
            "name": m.medicine_name,
            "dosage": m.dosage or "—",
            "frequency": m.frequency or "—",
            "notes": m.notes or "—",
            "prescriber": (m.prescribed_by.name or m.prescribed_by.phone) if m.prescribed_by else "—",
            "created_at": m.created_at,
        }
        for m in PatientMedication.objects(patient=profile).order_by("-created_at")
    ]
    vitals = [
        [
            v.recorded_at.strftime("%Y-%m-%d %H:%M") if v.recorded_at else "—",
            v.bp or "—", v.pulse if v.pulse is not None else "—",
            v.temperature if v.temperature is not None else "—",
            v.spo2 if v.spo2 is not None else "—",
            v.rbs if v.rbs is not None else "—",
            v.bipap_ventilator or "—", v.iv_fluids or "—",
            v.suction or "—", v.feeding_tube or "—",
            v.vomit_aspirate or "—", v.urine or "—", v.stool or "—",
            v.other or "—",
        ]
        for v in PatientVitals.objects(patient=profile).order_by("-recorded_at")
    ]
    notes = [
        [
            n.recorded_at.strftime("%Y-%m-%d %H:%M") if n.recorded_at else "—",
            (n.recorded_by.name or n.recorded_by.phone) if n.recorded_by else "—",
            n.content,
        ]
        for n in PatientDailyNote.objects(patient=profile).order_by("-recorded_at")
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
        "view_mode": view,
        "duties": duties,
        "duty_rows": [
            [
                d["nurse"], d["phone"], d["shift"], d["care_role"],
                f"₹{d['price']:.2f}",
                d["start"].strftime("%Y-%m-%d %H:%M") if d["start"] else "—",
                d["end"].strftime("%Y-%m-%d %H:%M") if d["end"] else "—",
                d["check_in"].strftime("%Y-%m-%d %H:%M") if d["check_in"] else "—",
                d["check_out"].strftime("%Y-%m-%d %H:%M") if d["check_out"] else "—",
                "Yes" if d["active"] else "No",
            ] for d in duties
        ],
        "visits": visits,
        "visit_rows": [
            [
                v["doctor"], v["phone"], v["status"],
                v["started"].strftime("%Y-%m-%d %H:%M") if v["started"] else "—",
                v["completed"].strftime("%Y-%m-%d %H:%M") if v["completed"] else "—",
                v["notes"],
            ] for v in visits
        ],
        "nurse_visit_rows": [
            [
                v["nurse"], v["phone"], v["status"],
                v["started"].strftime("%Y-%m-%d %H:%M") if v["started"] else "—",
                v["completed"].strftime("%Y-%m-%d %H:%M") if v["completed"] else "—",
                v["note"],
            ] for v in nurse_visits
        ],
        "medication_rows": [
            [
                m["name"], m["dosage"], m["frequency"], m["notes"],
                m["prescriber"],
                m["created_at"].strftime("%Y-%m-%d %H:%M") if m["created_at"] else "—",
            ] for m in medications
        ],
        "vitals_rows": vitals,
        "note_rows": notes,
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
    return_to = str(form.pop("return_to", ""))
    # panel URL User id par hai; assign_duty PatientProfile id expect karta hai
    profile = svc._patient_profile_or_404(patient_id)
    form["patient_id"] = str(profile.id)
    nurse_id = str(form.pop("nurse_id", "")).strip()
    if not nurse_id:
        raise HTTPException(status_code=400, detail="Select a nurse")
    nurse_svc.assign_duty(user, request, nurse_id, form, module="patients")
    detail = f"/admin/patients/{patient_id}"
    setup = f"{detail}/setup"
    return _redirect(setup if return_to == setup else detail, "Nurse assigned (duty created)")


@router.post("/patients/{patient_id}/assign-doctor")
async def patient_assign_doctor(
    request: Request, patient_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    result = svc.assign_doctor(user, request, patient_id, form)
    return _redirect(f"/admin/patients/{patient_id}", result["detail"])
