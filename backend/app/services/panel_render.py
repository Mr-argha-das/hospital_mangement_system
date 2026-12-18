"""Phase 5 — Jinja render helper: autoescape ON, common context (admin, menu,
csrf, flash), styled error pages. Kabhi user-input ko |safe mat do."""
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.models.user import User
from app.services.panel_auth import read_flash
from app.services.permission_map import menu_for

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"

env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),  # autoescape ON (spec)
    auto_reload=True,
)


def panel_user_from_request(request: Request) -> User | None:
    """Cookie JWT -> user (valid/active/tv match). Koi bhi fail -> None."""
    from app.core.security import decode_access_token

    raw = request.cookies.get("wecare_admin", "")
    if not raw:
        return None
    try:
        payload = decode_access_token(raw)
        user = User.objects(id=payload.get("sub")).first()
    except Exception:
        return None
    if user is None or not user.is_active:
        return None
    if int(payload.get("tv") or 0) != int(user.token_version or 0):
        return None
    if user.role != "ADMIN":
        return None
    return user


def render_panel(
    request: Request,
    template: str,
    context: dict | None = None,
    status_code: int = 200,
    admin: User | None = None,
) -> HTMLResponse:
    """Page render with common ctx. Flash cookie dikh ke delete ho jati hai."""
    user = admin if admin is not None else panel_user_from_request(request)
    flash = read_flash(request)
    csrf = request.cookies.get("wecare_csrf", "")
    ctx = {
        "request": request,
        "admin": user,
        "menu": menu_for(user),
        "csrf_token": csrf,
        "flash": flash,
        "active_path": request.url.path,
    }
    if context:
        ctx.update(context)
    html = env.get_template(template).render(**ctx)
    resp = HTMLResponse(html, status_code=status_code)
    if flash is not None:
        resp.delete_cookie("wecare_flash", path="/admin")
    return resp
