"""Panel staff module: list/search/create/edit/toggle (soft)."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from app.models.user import User
from app.routes.panel._common import module_guard
from app.services import panel_people_service as svc

router = APIRouter()


def _redirect(location: str, message: str) -> RedirectResponse:
    from app.services.panel_auth import set_flash

    resp = RedirectResponse(location, status_code=302)
    set_flash(resp, message, "success")
    return resp


@router.get("/staff")
def staff_list(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", svc.PAGE_SIZE_DEFAULT))
    except ValueError:
        page, page_size = 1, svc.PAGE_SIZE_DEFAULT
    q = request.query_params.get("q") or None
    rows, total = svc.list_staff(q, page, page_size)
    return render_panel(
        request, "admin/people/list.html",
        {
            "title": "Staff",
            "columns": [
                ("name", "Name"), ("phone", "Phone"),
                ("designation", "Designation"), ("department", "Department"),
                ("status", "Status"), ("created", "Joined"),
            ],
            "rows": rows, "total": total, "page": page, "page_size": page_size,
            "path": "/admin/staff",
            "q": q or "",
            "create_kind": "staff",
        },
        admin=user,
    )


@router.post("/staff/create")
async def staff_create(request: Request, user: User = Depends(module_guard)):
    form = dict(await request.form())
    result = svc.create_staff(user, request, form)
    return _redirect("/admin/staff", result["detail"])


@router.get("/staff/{staff_id}")
def staff_detail(request: Request, staff_id: str, user: User = Depends(module_guard)):
    from app.models.staff import StaffProfile
    from app.models.user import Role
    from app.services.panel_render import render_panel

    member = svc._user_or_404(staff_id, Role.STAFF)
    profile = StaffProfile.objects(user=member).first()
    return render_panel(
        request, "admin/people/staff_detail.html",
        {"member": member, "profile": profile},
        admin=user,
    )


@router.post("/staff/{staff_id}/update")
async def staff_update(
    request: Request, staff_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    result = svc.update_staff(user, request, staff_id, form)
    return _redirect(f"/admin/staff/{staff_id}", result["detail"])


@router.post("/staff/{staff_id}/toggle")
def staff_toggle(
    request: Request, staff_id: str, user: User = Depends(module_guard),
):
    result = svc.toggle_staff(user, request, staff_id)
    return _redirect(f"/admin/staff/{staff_id}", result["detail"])
