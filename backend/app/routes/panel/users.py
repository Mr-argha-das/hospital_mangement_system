"""Panel users module: admin management — list/search, create (role name +
module checklist; empty = SUPER w/ confirm), edit (password reset optional),
activate/deactivate (self-block + token bump)."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.models.user import User
from app.routes.panel._common import module_guard
from app.services import panel_users_service as svc

router = APIRouter()


def _redirect(location: str, message: str, category: str = "success") -> Response:
    from fastapi.responses import RedirectResponse

    from app.services.panel_auth import set_flash

    resp = RedirectResponse(location, status_code=302)
    set_flash(resp, message, category)
    return resp


def _module_choices(checked: list[str] | None = None) -> list[dict]:
    from app.core.permissions import ADMIN_MODULES
    from app.services.permission_map import MODULE_LABELS

    checked = set(checked or [])
    return [{"key": k, "label": MODULE_LABELS.get(k, k),
             "checked": k in checked} for k in ADMIN_MODULES]


@router.get("/users")
def users_page(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", 25))
    except ValueError:
        page, page_size = 1, 25
    q = request.query_params.get("q") or None
    rows, total = svc.list_admins(q, page, page_size)
    for r in rows:
        r["self"] = r["phone"] == user.phone
        r["cells"] = [r["name"], r["phone"], r["role_name"], r["access"],
                      "Active" if r["is_active"] else "Inactive"]
        r["actions"] = [
            {"label": "Edit", "url": f"/admin/users?edit_id={r['id']}"},
        ]
        if not r["self"]:
            r["actions"].append({
                "label": "Deactivate" if r["is_active"] else "Activate",
                "url": f"/admin/users/{r['id']}/toggle",
                "method": "POST",
                "confirm": "Admin ki active status badalni hai? "
                           "(deactivate se uske sessions mar jayenge)",
            })
    edit_id = request.query_params.get("edit_id") or ""
    form = {
        "heading": "Edit admin" if edit_id else "+ New admin",
        "action": (f"/admin/users/{edit_id}/update" if edit_id
                   else "/admin/users/create"),
        "submit": "Save",
        "fields": [
            {"name": "name", "label": "Name *", "required": True},
            {"name": "phone", "label": "Phone *", "type": "tel",
             "required": True},
            {"name": "password",
             "label": ("Password (blank = keep current)" if edit_id
                       else "Password * (min 8 chars)"),
             "type": "password"},
            {"name": "admin_role_name", "label": "Role name",
             "placeholder": "e.g. HR Admin"},
            {"name": "modules", "label": "Modules (khali = SUPER admin)",
             "type": "modules"},
        ],
        "values": {},
    }
    if edit_id:
        target = svc._admin_or_404(edit_id)
        form["values"] = {"name": target.name or "", "phone": target.phone,
                          "password": "", "admin_role_name": target.admin_role_name or ""}
        form["modules_checked"] = list(target.admin_permissions or [])
    return render_panel(
        request, "admin/generic/page.html",
        {
            "title_text": f"Admin users ({total})", "count": total,
            "columns": ["Name", "Phone", "Role name", "Access", "Status"],
            "rows": rows, "form": form,
            "module_choices": _module_choices(form.get("modules_checked")),
            "filters": {"action": "/admin/users", "fields": [
                {"name": "q", "label": "Search", "type": "text",
                 "value": q or "", "placeholder": "name / phone / role"},
            ]},
            "path": "/admin/users",
            "page": page, "page_size": page_size, "total": total,
        },
        admin=user,
    )


def _modules_from_form(form) -> list[str]:
    # FormData getlist (multi checkbox) — dict fallback mein comma values
    if hasattr(form, "getlist"):
        return [str(v) for v in form.getlist("modules")]
    raw = form.get("modules")
    return [raw] if raw else []


@router.post("/users/create")
async def user_create(request: Request, user: User = Depends(module_guard)):
    form = await request.form()
    confirm = bool(str(form.get("confirm_super") or ""))
    svc.create_admin(user, request, dict(form), _modules_from_form(form), confirm)
    return _redirect("/admin/users", "Admin created")


@router.post("/users/{admin_id}/update")
async def user_update(
    request: Request, admin_id: str, user: User = Depends(module_guard),
):
    form = await request.form()
    confirm = bool(str(form.get("confirm_super") or ""))
    svc.update_admin(user, request, admin_id, dict(form),
                     _modules_from_form(form), confirm)
    return _redirect("/admin/users", "Admin updated")


@router.post("/users/{admin_id}/toggle")
def user_toggle(
    request: Request, admin_id: str, user: User = Depends(module_guard),
):
    target = svc.toggle_admin(user, request, admin_id)   # self-block + tv bump
    return _redirect("/admin/users",
                     f"Admin {target.phone} is_active={target.is_active}")
