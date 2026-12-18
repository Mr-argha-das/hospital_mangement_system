"""Phase 5 — admin panel auth primitives: session cookies, CSRF (double-submit),
login rate-limit (5/10min per IP+phone), flash messages.

- Token cookie: HttpOnly, SameSite=Lax, Secure = settings.COOKIE_SECURE, 24h.
- CSRF cookie: must be readable by JS/forms (non-HttpOnly); every state-changing
  POST/PUT/DELETE par double-submit match — miss/invalid = 403.
"""
import hmac
import secrets
import time
from datetime import datetime, timezone

from fastapi import HTTPException, Request, Response

from app.core.config import settings
from app.core.security import create_access_token
from app.models.user import User

ADMIN_COOKIE = "wecare_admin"      # HttpOnly JWT session
CSRF_COOKIE = "wecare_csrf"        # double-submit token (JS-readable)
CSRF_HEADER = "X-CSRF-Token"       # JSON actions ise bhejte hain
FLASH_COOKIE = "wecare_flash"      # ek baar dikhne wala message

COOKIE_PATH = "/admin"
_RATE_WINDOW_SECONDS = 600         # 10 minute
_RATE_LIMIT = 5                    # 5 failed logins

# in-memory: key = "ip|phone" -> [failure timestamps] (single-process OK)
_LOGIN_FAILURES: dict[str, list[float]] = {}


def reset_login_rate() -> None:
    """Tests/refresh par rate-limit state saaf."""
    _LOGIN_FAILURES.clear()


def _rate_key(request: Request, phone: str) -> str:
    ip = request.client.host if request.client else "?"
    return f"{ip}|{phone}"


def check_login_rate(request: Request, phone: str) -> None:
    """5 failures / 10 min ke baad 429 (6th attempt blocked)."""
    key = _rate_key(request, phone)
    now = time.monotonic()
    stamps = [t for t in _LOGIN_FAILURES.get(key, []) if now - t < _RATE_WINDOW_SECONDS]
    _LOGIN_FAILURES[key] = stamps
    if len(stamps) >= _RATE_LIMIT:
        raise HTTPException(status_code=429, detail="Too many attempts — try again in 10 minutes")


def record_login_failure(request: Request, phone: str) -> None:
    key = _rate_key(request, phone)
    _LOGIN_FAILURES.setdefault(key, []).append(time.monotonic())


def clear_login_failures(request: Request, phone: str) -> None:
    _LOGIN_FAILURES.pop(_rate_key(request, phone), None)


# ---------------------------------------------------------------- session cookies
def issue_admin_session(response: Response, user: User) -> str:
    """Token + CSRF cookies set (HttpOnly token / JS-readable CSRF)."""
    token = create_access_token(user)
    max_age = settings.ADMIN_SESSION_MAX_AGE
    response.set_cookie(
        ADMIN_COOKIE, token,
        max_age=max_age, path=COOKIE_PATH,
        httponly=True, samesite="lax", secure=settings.COOKIE_SECURE,
    )
    csrf = generate_csrf_token()
    response.set_cookie(
        CSRF_COOKIE, csrf,
        max_age=max_age, path=COOKIE_PATH,
        httponly=False, samesite="lax", secure=settings.COOKIE_SECURE,  # JS reads it
    )
    return csrf


def clear_admin_session(response: Response) -> None:
    for name in (ADMIN_COOKIE, CSRF_COOKIE, FLASH_COOKIE):
        response.delete_cookie(name, path=COOKIE_PATH)


# ---------------------------------------------------------------- CSRF
def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


async def csrf_guard(request: Request) -> None:
    """Router-level guard (panel). GET skip; header ya form _csrf check."""
    if request.method not in ("POST", "PUT", "DELETE", "PATCH"):
        return
    cookie = request.cookies.get(CSRF_COOKIE, "")
    supplied = request.headers.get(CSRF_HEADER, "")
    if not supplied:
        form = await request.form()
        supplied = str(form.get("_csrf") or "")
    if not cookie or not supplied or not hmac.compare_digest(cookie, supplied):
        raise HTTPException(status_code=403, detail="CSRF token missing/invalid")


# ---------------------------------------------------------------- flash
def set_flash(response: Response, message: str, category: str = "info") -> None:
    """Chhota message agle page par dikhane ke liye (cookie, 60s)."""
    value = f"{category}|{message}"
    response.set_cookie(
        FLASH_COOKIE, value, max_age=60, path=COOKIE_PATH,
        httponly=True, samesite="lax", secure=settings.COOKIE_SECURE,
    )


def read_flash(request: Request) -> dict | None:
    raw = request.cookies.get(FLASH_COOKIE, "")
    if not raw or "|" not in raw:
        return None
    category, _, message = raw.partition("|")
    return {"category": category, "message": message}


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)
