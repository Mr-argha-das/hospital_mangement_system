"""Panel auth: GET/POST /admin/login, POST /admin/logout.

- Sirf role == ADMIN log in kar sakta hai (403 baaki sabko).
- Rate limit: 5 failed / 10 min per IP+phone -> 429.
- Success: HttpOnly cookie (24h) + CSRF cookie; audit LOGIN row.
- Logout: cookie clear + token_version bump (kill-switch) + audit LOGOUT.
"""
from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response

from app.core.permissions import is_super_admin
from app.core.security import normalize_phone, verify_password
from app.models.user import Role, User
from app.services.audit_service import log_audit
from app.services.panel_auth import (
    check_login_rate,
    clear_login_failures,
    clear_admin_session,
    issue_admin_session,
    record_login_failure,
)
from app.services.panel_render import panel_user_from_request, render_panel
from app.services.permission_map import first_allowed_admin_path

router = APIRouter()


@router.get("/login")
def login_page(request: Request):
    """Login form — pehli baar CSRF cookie generate+set (double-submit)."""
    if panel_user_from_request(request) is not None:
        raise _redirect("/admin")
    from app.core.config import settings as cfg
    from app.services.panel_auth import CSRF_COOKIE, generate_csrf_token

    existing = request.cookies.get(CSRF_COOKIE, "")
    csrf = existing or generate_csrf_token()
    resp = render_panel(
        request, "admin/login.html", {"error": None, "csrf_token": csrf}
    )
    if not existing:
        resp.set_cookie(
            CSRF_COOKIE, csrf,
            max_age=cfg.ADMIN_SESSION_MAX_AGE, path="/admin",
            httponly=False, samesite="lax", secure=cfg.COOKIE_SECURE,
        )
    return resp


@router.post("/login")
def login_submit(
    request: Request,
    response: Response,
    phone: str = Form(...),
    password: str = Form(...),
):
    raw_phone = normalize_phone(phone)
    try:
        check_login_rate(request, raw_phone)  # 5/10min -> 429
    except HTTPException:
        # re-render the styled page for the browser (same form)
        return render_panel(
            request, "admin/login.html",
            {"error": "Too many attempts — try again in 10 minutes"},
            status_code=429,
        )

    user = User.objects(phone=raw_phone).first()
    if user is None or not verify_password(password, user.password_hash):
        record_login_failure(request, raw_phone)
        return render_panel(
            request, "admin/login.html",
            {"error": "Invalid phone or password"}, status_code=401,
        )
    if user.role != Role.ADMIN:
        record_login_failure(request, raw_phone)
        return render_panel(
            request, "admin/login.html",
            {"error": "Admin panel is for administrators only"}, status_code=403,
        )
    if not user.is_active:
        record_login_failure(request, raw_phone)
        return render_panel(
            request, "admin/login.html",
            {"error": "Account is blocked"}, status_code=403,
        )

    clear_login_failures(request, raw_phone)
    # RedirectResponse par cookies set — injected Response param exception
    # path mein merge nahi hota (FastAPI gotcha)
    from fastapi.responses import RedirectResponse

    from app.services.panel_auth import set_flash

    target = first_allowed_admin_path(user) or "/admin"
    redirect = RedirectResponse(target, status_code=302)
    issue_admin_session(redirect, user)
    set_flash(redirect, f"Welcome, {user.name or user.phone}", "success")
    log_audit(
        request, user, action="login", module="settings",
        target_id=str(user.id), summary=f"Panel login ({'super' if is_super_admin(user) else 'restricted'})",
    )
    return redirect


@router.post("/logout")
def logout(request: Request):
    """Cookie clear + token_version bump (app ke saare JWT bhi mar jate hain)."""
    # csrf_guard router-level chal chuka hai
    from fastapi.responses import RedirectResponse

    current = panel_user_from_request(request)
    redirect = RedirectResponse("/admin/login", status_code=302)
    clear_admin_session(redirect)
    if current is not None:
        current.bump_token_version()
        current.save()
        log_audit(
            request, current, action="logout", module="settings",
            target_id=str(current.id), summary="Panel logout (tv bumped)",
        )
    return redirect


def _redirect(location: str) -> HTTPException:
    """302 via HTTPException — main.py ka handler RedirectResponse banata hai."""
    return HTTPException(status_code=302, headers={"Location": location})
