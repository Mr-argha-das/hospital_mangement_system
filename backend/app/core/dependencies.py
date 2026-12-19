"""Auth dependencies: current user, role guard, permission guard.

Har protected route yahan se guzarta hai:
  token decode -> user lookup -> is_active check -> token_version (kill-switch) check.
Any failure -> 401 {"detail": ...} (the app clears the token on 401 and redirects to login).
"""
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.permissions import has_permission
from app.core.security import decode_access_token
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False, scheme_name="Bearer")


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> User:
    if credentials is None or not credentials.credentials:
        raise _unauthorized("Not authenticated")

    try:
        payload = decode_access_token(credentials.credentials)
    except Exception:
        raise _unauthorized("Token expired or invalid")

    user_id = payload.get("sub")
    if not user_id:
        raise _unauthorized("Token expired or invalid")

    try:
        user = User.objects(id=user_id).first()
    except Exception:
        raise _unauthorized("Token expired or invalid")

    if user is None:
        raise _unauthorized("Token expired or invalid")
    if not user.is_active:
        # block -> 401 -> app token delete karke login screen par jata hai
        raise _unauthorized("Account is blocked")
    if int(payload.get("tv") or 0) != int(user.token_version or 0):
        # kill-switch trip ho chuka (logout / password change / block)
        raise _unauthorized("Token has been revoked")
    return user


def require_roles(*roles: str):
    """Role allow-list guard — Phase 2+ ke routes ke liye."""

    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="Insufficient role")
        return user

    return dependency


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "ADMIN":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


def require_permission(module: str):
    """Admin module guard — 26-module permission system (super-admin rule yahin lagta hai)."""

    def dependency(user: User = Depends(get_current_user)) -> User:
        if not has_permission(user, module):
            raise HTTPException(status_code=403, detail="Permission denied")
        return user

    return dependency
