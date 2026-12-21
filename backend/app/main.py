"""WeCare HMS — FastAPI entrypoint.

Yahan milta hai: app + CORS + router includes + static mount + lifespan
(DB connect) + default admin creation (env se, hashed password).
"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.core.database import connect_db, disconnect_db
from app.core.security import hash_password, normalize_phone
from app.models.user import Role, User
from app.routes import admin as admin_routes
from app.routes import auth as auth_routes
from app.routes import billing as billing_routes
from app.routes import doctor as doctor_routes
from app.routes import md as md_routes
from app.routes import notification as notification_routes
from app.routes import nurse as nurse_routes
from app.routes import nurse_face as nurse_face_routes
from app.routes import patient as patient_routes
from app.routes import payslip as payslip_routes
from app.routes import payments as payments_routes
from app.routes import relative as relative_routes
from app.routes import settings_public as settings_routes
from app.routes import sos as sos_routes
from app.routes import staff as staff_routes
from app.routes.panel import router as panel_routes

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("wecare")

BASE_DIR = Path(__file__).resolve().parent


def ensure_default_admin() -> User:
    """Boot par env wala super-admin banao — password hamesha hashed (rule 2).

    admin_permissions khali list rakhi gayi hai => full access (rule 5).
    """
    phone = normalize_phone(settings.DEFAULT_ADMIN_PHONE)
    existing = User.objects(phone=phone).first()
    if existing is not None:
        return existing  # pehle se bana hua — dobara mat touch karo

    admin = User(
        role=Role.ADMIN,
        phone=phone,
        name=settings.DEFAULT_ADMIN_NAME,
        password_hash=hash_password(settings.DEFAULT_ADMIN_PASSWORD),
        is_active=True,
        admin_permissions=[],
        token_version=0,
    ).save()
    logger.info("Default super admin created (phone ending %s)", phone[-4:])
    return admin


@asynccontextmanager
async def lifespan(app: FastAPI):
    connect_db()
    ensure_default_admin()
    yield
    disconnect_db()


app = FastAPI(
    title="WeCare HMS API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Routers (phase-wise add hote rahenge) ---
app.include_router(auth_routes.router)
app.include_router(nurse_routes.router)
app.include_router(patient_routes.router)
app.include_router(doctor_routes.router)
app.include_router(staff_routes.router)
app.include_router(relative_routes.router)
app.include_router(md_routes.router)
app.include_router(nurse_face_routes.router)
app.include_router(admin_routes.router)
# --- Phase 4 ---
app.include_router(payments_routes.router)
app.include_router(billing_routes.router)
app.include_router(sos_routes.router)
app.include_router(notification_routes.router)
app.include_router(payslip_routes.router)
app.include_router(settings_routes.router)
# --- Phase 5: admin panel (Jinja, cookie auth) ---
app.include_router(panel_routes)

# --- Static mounts ---
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
UPLOADS_DIR = BASE_DIR / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")


@app.get("/health", tags=["health"])
def health() -> dict:
    return {"status": "ok", "app": settings.APP_NAME}


# ---------------------------------------------------------------- Phase 5: panel
@app.middleware("http")
async def security_headers(request, call_next):
    """Panel pages par CSP + X-Frame-Options DENY (clickjacking guard)."""
    resp = await call_next(request)
    if request.url.path.startswith("/admin"):
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: https://*.tile.openstreetmap.org; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'"
        )
    return resp


def _wants_html(request) -> bool:
    """Browser (Accept: text/html) ko styled page; API clients ko JSON."""
    return "text/html" in request.headers.get("accept", "").lower()


from fastapi.responses import RedirectResponse  # noqa: E402
from starlette.exceptions import HTTPException as StarletteHTTPException  # noqa: E402


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request, exc: StarletteHTTPException):
    """<400 (redirect) -> RedirectResponse; browser ko styled HTML page;
    API clients (Accept JSON) ko waise bhi {"detail": ...} JSON."""
    status = exc.status_code
    headers = dict(exc.headers or {})
    if status < 400 and "Location" in headers:
        return RedirectResponse(headers["Location"], status_code=status)
    if _wants_html(request):
        from starlette.concurrency import run_in_threadpool

        from app.services.panel_render import render_panel

        tpl_code = status if status in (403, 404, 500) else 403
        return await run_in_threadpool(
            render_panel, request,
            f"admin/errors/{tpl_code}.html",
            {"detail": exc.detail}, status,
        )
    from fastapi.responses import JSONResponse

    return JSONResponse(
        {"detail": exc.detail}, status_code=status, headers=headers or None
    )


@app.exception_handler(Exception)
async def unhandled_error(request, exc: Exception):
    logger.exception("Unhandled error on %s", request.url.path)
    if _wants_html(request):
        from starlette.concurrency import run_in_threadpool

        from app.services.panel_render import render_panel

        return await run_in_threadpool(
            render_panel, request, "admin/errors/500.html", {}, 500
        )
    from fastapi.responses import JSONResponse

    return JSONResponse({"detail": "Internal server error"}, status_code=500)
