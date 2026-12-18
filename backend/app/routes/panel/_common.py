"""Panel ke shared route dependencies: cookie auth + module permission guard.
Har naya panel route file inhi ko use karega."""
from fastapi import Depends, HTTPException, Request

from app.core.permissions import has_permission
from app.models.user import User
from app.services.panel_render import panel_user_from_request
from app.services.permission_map import (
    MODULE_EXEMPT_PATHS,
    module_for_path,
    module_visible,
)


def panel_admin(request: Request) -> User:
    """Cookie session -> ADMIN user. Missing/invalid -> 302 login."""
    user = panel_user_from_request(request)
    if user is None:
        raise HTTPException(status_code=302, headers={"Location": "/admin/login"})
    return user


def module_guard(request: Request, user: User = Depends(panel_admin)) -> User:
    """URL -> module -> permission. Forbidden -> 403 page.
    login/logout exempt (module check nahi). Feature-flag-hidden module
    (billing/payments flag off) -> 404: code intact, URL gayab dikhta hai."""
    module = module_for_path(request.url.path)
    if module and module not in MODULE_EXEMPT_PATHS:
        if not module_visible(module):
            raise HTTPException(status_code=404, detail="Page not found")
        if not has_permission(user, module):
            raise HTTPException(
                status_code=403, detail="You do not have access to this module"
            )
    return user
