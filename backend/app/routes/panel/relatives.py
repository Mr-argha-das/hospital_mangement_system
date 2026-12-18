"""Panel relatives module: access requests (approve + permission checkboxes),
relative users (create/edit/activate-deactivate)."""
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


@router.get("/relatives")
def relatives_page(request: Request, user: User = Depends(module_guard)):
    from app.models.patient import RELATIVE_PERMISSIONS
    from app.services.panel_render import render_panel

    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", svc.PAGE_SIZE_DEFAULT))
    except ValueError:
        page, page_size = 1, svc.PAGE_SIZE_DEFAULT
    status = request.query_params.get("status") or None
    q = request.query_params.get("q") or None
    rows, total = svc.list_relative_accesses(status, page, page_size)
    return render_panel(
        request, "admin/relatives/page.html",
        {
            "rows": rows, "total": total, "page": page, "page_size": page_size,
            "path": "/admin/relatives",
            "status": status or "",
            "users": svc.list_relative_users(q),
            "permissions": RELATIVE_PERMISSIONS,
        },
        admin=user,
    )


@router.post("/relatives/access/{access_id}/approve")
async def relative_approve(
    request: Request, access_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    result = svc.approve_relative_access(user, request, access_id, form)
    return _redirect("/admin/relatives", result["detail"])


@router.post("/relatives/users/create")
async def relative_create(
    request: Request, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    result = svc.create_relative_user(user, request, form)
    return _redirect("/admin/relatives", result["detail"])


@router.post("/relatives/users/{user_id}/update")
async def relative_update(
    request: Request, user_id: str, user: User = Depends(module_guard),
):
    form = dict(await request.form())
    result = svc.update_relative_user(user, request, user_id, form)
    return _redirect("/admin/relatives", result["detail"])


@router.post("/relatives/users/{user_id}/toggle")
def relative_toggle(
    request: Request, user_id: str, user: User = Depends(module_guard),
):
    result = svc.toggle_relative_user(user, request, user_id)
    return _redirect("/admin/relatives", result["detail"])
