"""Panel doctors module: list/search/create/edit/toggle (soft)."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from app.models.user import HospitalModel, User
from app.routes.panel._common import module_guard
from app.services import panel_people_service as svc

router = APIRouter()


def _redirect(location: str, message: str) -> RedirectResponse:
    from app.services.panel_auth import set_flash

    resp = RedirectResponse(location, status_code=302)
    set_flash(resp, message, "success")
    return resp


@router.get("/doctors")
def doctors_list(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", svc.PAGE_SIZE_DEFAULT))
    except ValueError:
        page, page_size = 1, svc.PAGE_SIZE_DEFAULT
    q = request.query_params.get("q") or None
    rows, total = svc.list_doctors(q, page, page_size)
    return render_panel(
        request, "admin/people/list.html",
        {
            "title": "Doctors",
            "columns": [
                ("name", "Name"), ("phone", "Phone"),
                ("specialization", "Specialization"),
                ("hospital", "Hospital"),
                ("status", "Status"), ("created", "Joined"),
            ],
            "rows": rows, "total": total, "page": page, "page_size": page_size,
            "path": "/admin/doctors",
            "q": q or "",
            "create_kind": "doctor",
            "hospitals": list(HospitalModel.objects(is_active=True).order_by("name")),
        },
        admin=user,
    )


@router.post("/doctors/create")
async def doctor_create(request: Request, user: User = Depends(module_guard)):
    form = dict(await request.form())
    result = svc.create_doctor(user, request, form)
    return _redirect("/admin/doctors", result["detail"])


@router.get("/doctors/{doctor_id}")
def doctor_detail(request: Request, doctor_id: str, user: User = Depends(module_guard)):
    from app.models.doctor import DoctorVisit
    from app.models.user import Role
    from app.services.panel_render import render_panel

    doctor = svc._user_or_404(doctor_id, Role.DOCTOR)
    from app.models.doctor import DoctorProfile

    profile = DoctorProfile.objects(user=doctor).first()
    hospitals = list(HospitalModel.objects(is_active=True).order_by("name"))
    if doctor.hospital and all(str(h.id) != str(doctor.hospital.id) for h in hospitals):
        hospitals.append(doctor.hospital)
    visits = [
        {
            "patient": v.patient.name or v.patient.user.phone,
            "status": v.status,
            "started": v.started_at.strftime("%Y-%m-%d %H:%M") if v.started_at else "—",
        }
        for v in DoctorVisit.objects(doctor=doctor).order_by("-started_at").limit(20)
    ]
    ctx = {
        "doctor": doctor,
        "profile": profile,
        "hospitals": hospitals,
        "visit_rows": [[v["patient"], v["status"], v["started"]] for v in visits],
    }
    return render_panel(request, "admin/people/doctor_detail.html", ctx, admin=user)


@router.post("/doctors/{doctor_id}/update")
async def doctor_update(
    request: Request, doctor_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    result = svc.update_doctor(user, request, doctor_id, form)
    return _redirect(f"/admin/doctors/{doctor_id}", result["detail"])


@router.post("/doctors/{doctor_id}/toggle")
def doctor_toggle(
    request: Request, doctor_id: str, user: User = Depends(module_guard),
):
    result = svc.toggle_doctor(user, request, doctor_id)
    return _redirect(f"/admin/doctors/{doctor_id}", result["detail"])
