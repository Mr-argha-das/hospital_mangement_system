"""Panel nurses module: list/search/pagination + detail + actions
(approve/reject/verify/block/face-reset/duty) + gated document proxy.
Path mapping: /admin/nurses* -> nurses, /admin/self-registered -> self_registered,
/admin/blocked-nurses -> blocked_nurses, /admin/caretaker -> caretaker."""
from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse

from app.models.user import User
from app.routes.panel._common import module_guard
from app.services import panel_nurse_service as svc

router = APIRouter()


# ---------------------------------------------------------------- lists
def _list_ctx(
    request: Request, rows, total, page, page_size, title: str, path: str,
    create_path: str | None = None, create_label: str = "Add Staff",
    care_role_options: list[str] | None = None,
) -> dict:
    return {
        "title": title,
        "rows": rows,
        "total": total,
        "page": page,
        "page_size": page_size,
        "path": path,
        "q": request.query_params.get("q", ""),
        "status": request.query_params.get("status", ""),
        "create_path": create_path,
        "create_label": create_label,
        "care_role_options": care_role_options or [],
    }


def _page_args(request: Request) -> tuple[int, int]:
    try:
        page = int(request.query_params.get("page", 1))
    except ValueError:
        page = 1
    try:
        page_size = int(request.query_params.get("page_size", svc.PAGE_SIZE_DEFAULT))
    except ValueError:
        page_size = svc.PAGE_SIZE_DEFAULT
    return page, page_size


@router.get("/nurses")
def nurses_list(request: Request, user: User = Depends(module_guard)):
    page, page_size = _page_args(request)
    q = request.query_params.get("q") or None
    status = request.query_params.get("status") or None
    rows, total = svc.list_nurses(q, status, page, page_size)
    from app.models.nurse import CARE_ROLES
    from app.services.panel_render import render_panel

    return render_panel(
        request, "admin/nurses/list.html",
        _list_ctx(request, rows, total, page, page_size, "Nurses", "/admin/nurses",
                  create_path="/admin/nurses/create", create_label="Add Nurse",
                  care_role_options=CARE_ROLES),
        admin=user,
    )


@router.get("/nurses/pending")
def nurses_pending(request: Request, user: User = Depends(module_guard)):
    """Approval queue (dashboard ka link)."""
    page, page_size = _page_args(request)
    q = request.query_params.get("q") or None
    rows, total = svc.list_pending(q, page, page_size)
    from app.services.panel_render import render_panel

    return render_panel(
        request, "admin/nurses/list.html",
        _list_ctx(request, rows, total, page, page_size,
                  "Pending Approvals", "/admin/nurses/pending"),
        admin=user,
    )


@router.get("/self-registered")
def self_registered(request: Request, user: User = Depends(module_guard)):
    page, page_size = _page_args(request)
    q = request.query_params.get("q") or None
    rows, total = svc.list_pending(q, page, page_size)
    from app.services.panel_render import render_panel

    return render_panel(
        request, "admin/nurses/list.html",
        _list_ctx(request, rows, total, page, page_size,
                  "Self Registered (PENDING)", "/admin/self-registered"),
        admin=user,
    )


@router.get("/blocked-nurses")
def blocked_nurses(request: Request, user: User = Depends(module_guard)):
    page, page_size = _page_args(request)
    q = request.query_params.get("q") or None
    rows, total = svc.list_blocked(q, page, page_size)
    from app.services.panel_render import render_panel

    return render_panel(
        request, "admin/nurses/list.html",
        _list_ctx(request, rows, total, page, page_size,
                  "Blocked Nurses", "/admin/blocked-nurses"),
        admin=user,
    )


@router.get("/caretaker")
def caretaker_list(request: Request, user: User = Depends(module_guard)):
    page, page_size = _page_args(request)
    q = request.query_params.get("q") or None
    rows, total = svc.list_caretaker(q, page, page_size)
    from app.services.panel_render import render_panel

    return render_panel(
        request, "admin/nurses/list.html",
        _list_ctx(request, rows, total, page, page_size,
                  "Caretakers", "/admin/caretaker",
                  create_path="/admin/caretaker/create", create_label="Add Caretaker",
                  care_role_options=["CARETAKER", "BABY_CARETAKER"]),
        admin=user,
    )


# ---------------------------------------------------------------- create
@router.post("/nurses/create")
def nurse_create(
    request: Request,
    name: str = Form(default=""),
    phone: str = Form(default=""),
    password: str = Form(default=""),
    care_role: str = Form(default="NURSING"),
    father_name: str = Form(default=""),
    gender: str = Form(default=""),
    permanent_address: str = Form(default=""),
    alternative_address: str = Form(default=""),
    user: User = Depends(module_guard),
):
    from app.models.nurse import CARE_ROLES

    svc.create_staff(
        user, request,
        {"name": name, "phone": phone, "password": password, "care_role": care_role,
         "father_name": father_name, "gender": gender,
         "permanent_address": permanent_address, "alternative_address": alternative_address},
        module="nurses", allowed_care_roles=CARE_ROLES,
        default_care_role="NURSING",
    )
    return _flash_redirect("/admin/nurses", "Nurse created")


@router.post("/caretaker/create")
def caretaker_create(
    request: Request,
    name: str = Form(default=""),
    phone: str = Form(default=""),
    password: str = Form(default=""),
    care_role: str = Form(default="CARETAKER"),
    father_name: str = Form(default=""),
    gender: str = Form(default=""),
    permanent_address: str = Form(default=""),
    alternative_address: str = Form(default=""),
    user: User = Depends(module_guard),
):
    svc.create_staff(
        user, request,
        {"name": name, "phone": phone, "password": password, "care_role": care_role,
         "father_name": father_name, "gender": gender,
         "permanent_address": permanent_address, "alternative_address": alternative_address},
        module="caretaker", allowed_care_roles=["CARETAKER", "BABY_CARETAKER"],
        default_care_role="CARETAKER",
    )
    return _flash_redirect("/admin/caretaker", "Caretaker created")


# ---------------------------------------------------------------- detail + actions
@router.get("/nurses/{nurse_id}")
def nurse_detail(request: Request, nurse_id: str, user: User = Depends(module_guard)):
    ctx = svc.detail(nurse_id)
    from app.models.nurse import CARE_ROLES, DUTY_TYPES, SHIFTS
    from app.models.patient import PatientProfile
    from app.services.panel_render import render_panel

    from mongoengine import Q

    patients = [
        {"id": str(p.id), "name": p.name or p.user.phone}
        for p in PatientProfile.objects(
            (Q(status="OPEN") | Q(status__exists=False))
            & (Q(is_archived=False) | Q(is_archived__exists=False))
        ).order_by("name").limit(500)
    ]
    # Jinja macro-arg comprehension nahi chalta — rows Python mein banao
    duty_rows = [
        [
            d["patient"], d["shift"], d["care_role"],
            (d["price"] / 100) if d["price"] else "—",
            "Yes" if d["active"] else "No",
            d["start"].strftime("%Y-%m-%d") if d["start"] else "—",
        ]
        for d in ctx["duties"]
    ]
    ctx.update(
        {
            "patients": patients,
            "shifts": SHIFTS,
            "care_roles": CARE_ROLES,
            "duty_types": DUTY_TYPES,
            "duty_rows": duty_rows,
        }
    )
    return render_panel(request, "admin/nurses/detail.html", ctx, admin=user)


def _flash_redirect(location: str, message: str, category: str = "success") -> RedirectResponse:
    """302 + flash cookie (base.html dikhata hai aur delete karta hai)."""
    from app.services.panel_auth import set_flash

    resp = RedirectResponse(location, status_code=302)
    set_flash(resp, message, category)
    return resp


@router.post("/nurses/{nurse_id}/update")
async def nurse_update(
    request: Request, nurse_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    svc.update_nurse_profile(user, request, nurse_id, form)
    return _flash_redirect(f"/admin/nurses/{nurse_id}", "Profile updated")


@router.post("/nurses/{nurse_id}/documents")
async def nurse_documents_update(
    request: Request, nurse_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    svc.update_nurse_documents(user, request, nurse_id, form)
    return _flash_redirect(f"/admin/nurses/{nurse_id}", "Nurse documents updated")


@router.post("/nurses/{nurse_id}/approve")
def nurse_approve(
    request: Request, nurse_id: str,
    reason: str = Form(""), user: User = Depends(module_guard),
):
    svc.approve(user, request, nurse_id, reason)
    return _flash_redirect(f"/admin/nurses/{nurse_id}", "Nurse approved")


@router.post("/nurses/{nurse_id}/reject")
def nurse_reject(
    request: Request, nurse_id: str,
    # NOTE: FastAPI "" (empty form) ko missing maanta hai — default do aur
    # zaroorat service mein check ho (400)
    reason: str = Form(default=""), user: User = Depends(module_guard),
):
    svc.reject(user, request, nurse_id, reason)
    return _flash_redirect(f"/admin/nurses/{nurse_id}", "Nurse rejected", "error")


@router.post("/nurses/{nurse_id}/verify-police")
def nurse_verify_police(
    request: Request, nurse_id: str,
    status: str = Form("VERIFIED"), user: User = Depends(module_guard),
):
    svc.verify_police(user, request, nurse_id, status)
    return _flash_redirect(f"/admin/nurses/{nurse_id}", "Police verification updated")


@router.post("/nurses/{nurse_id}/verify-signature")
def nurse_verify_signature(
    request: Request, nurse_id: str,
    value: str = Form("true"), user: User = Depends(module_guard),
):
    svc.verify_signature(user, request, nurse_id, value == "true")
    return _flash_redirect(f"/admin/nurses/{nurse_id}", "Signature status updated")


@router.post("/nurses/{nurse_id}/block")
def nurse_block(request: Request, nurse_id: str, user: User = Depends(module_guard)):
    svc.block(user, request, nurse_id)
    return _flash_redirect(f"/admin/nurses/{nurse_id}", "Nurse blocked", "error")


@router.post("/nurses/{nurse_id}/unblock")
def nurse_unblock(request: Request, nurse_id: str, user: User = Depends(module_guard)):
    svc.unblock(user, request, nurse_id)
    return _flash_redirect(f"/admin/nurses/{nurse_id}", "Nurse unblocked")


@router.post("/nurses/{nurse_id}/face-reset")
def nurse_face_reset(request: Request, nurse_id: str, user: User = Depends(module_guard)):
    svc.reset_face(user, request, nurse_id)
    return _flash_redirect(f"/admin/nurses/{nurse_id}", "Face enrollment reset", "error")


@router.post("/nurses/{nurse_id}/duty")
async def nurse_assign_duty(
    request: Request, nurse_id: str, user: User = Depends(module_guard),
):
    form = await request.form()
    svc.assign_duty(user, request, nurse_id, dict(form))
    return _flash_redirect(f"/admin/nurses/{nurse_id}", "Duty assigned")


# ---------------------------------------------------------------- document proxy
@router.get("/nurses/{nurse_id}/doc")
def nurse_document(
    request: Request, nurse_id: str,
    field: str, idx: int = 0, user: User = Depends(module_guard),
):
    """KYC/doc preview — SIRF logged-in admins (public URL nahi).
    Stored path uploads/ ke under hi serve hoti hai (traversal guard)."""
    value = svc.document_value(nurse_id, field, idx)
    if not value:
        raise HTTPException(status_code=404, detail="Document not found")
    if value.startswith(("http://", "https://")):
        return RedirectResponse(value)  # browser khud fetch karega (SSRF nahi)

    from pathlib import Path

    if value.startswith("private:"):
        private_root = (Path(__file__).resolve().parents[2] / "private_uploads").resolve()
        target = (private_root / value.removeprefix("private:")).resolve()
        root = private_root
    else:
        root = (Path(__file__).resolve().parents[2] / "uploads").resolve()
        target = (root / value).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise HTTPException(status_code=404, detail="Document file not found")
    return FileResponse(target)
