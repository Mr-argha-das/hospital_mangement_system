"""Panel users service: admin accounts create/edit (role name + module
checklist) + activate/deactivate. Empty checklist = SUPER admin — uske liye
explicit confirm checkbox route-level par check hota hai (yahan validation).
Har mutation AdminAuditLog likhta hai; deactivate = token_version bump."""
from fastapi import HTTPException, Request
from mongoengine import Q

from app.core.config import settings as cfg
from app.core.security import hash_password, normalize_phone
from app.core.permissions import ADMIN_MODULES
from app.models.user import Role, User
from app.services.audit_service import log_audit

PASSWORD_MIN = 8


def list_admins(q: str | None, page: int, page_size: int) -> tuple[list[dict], int]:
    page, page_size = max(page, 1), min(max(page_size, 1), 100)
    base = User.objects(role=Role.ADMIN)
    if q:
        base = base.filter(Q(phone__icontains=q) | Q(name__icontains=q)
                           | Q(admin_role_name__icontains=q))
    total = base.count()
    rows = []
    for a in base.order_by("created_at").skip((page - 1) * page_size).limit(page_size):
        perms = list(a.admin_permissions or [])
        rows.append(
            {
                "id": str(a.id),
                "name": a.name or "—",
                "phone": a.phone,
                "role_name": a.admin_role_name or "—",
                "access": "SUPER" if not perms else f"{len(perms)} modules",
                "permissions": perms,
                "is_active": a.is_active,
                "self": False,   # route mein current admin se match hoga
            }
        )
    return rows, total


def _admin_or_404(admin_id: str) -> User:
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        u = User.objects(id=ObjectId(admin_id), role=Role.ADMIN).first()
    except (InvalidId, TypeError):
        u = None
    if u is None:
        raise HTTPException(status_code=404, detail="Admin not found")
    return u


def _clean_modules(form_modules: list) -> list[str]:
    """Har value comma-se bhi split hoti hai (form-encoding multi-value ke
    alawa 'nurses,patients' jaisi single value bhi chalti hai)."""
    seen: list[str] = []
    for raw in form_modules:
        for m in str(raw).split(","):
            m = m.strip()
            if m in ADMIN_MODULES and m not in seen:
                seen.append(m)
    return seen


def create_admin(admin: User, request: Request, form: dict,
                 form_modules: list, confirm_super: bool) -> User:
    name = str(form.get("name") or "").strip()
    phone = normalize_phone(str(form.get("phone") or ""))
    password = str(form.get("password") or "")
    role_name = str(form.get("admin_role_name") or "").strip()[:100]
    if not name:
        raise HTTPException(status_code=400, detail="Name is required")
    if not phone or len(phone) != 10 or not phone.isdigit():
        raise HTTPException(status_code=400, detail="Phone must be 10 digits")
    if len(password) < PASSWORD_MIN:
        raise HTTPException(status_code=400,
                            detail=f"Password must be at least {PASSWORD_MIN} characters")
    if User.objects(phone=phone).count() > 0:
        raise HTTPException(status_code=409, detail="Phone is already registered")

    modules = _clean_modules(form_modules)
    if not modules and not confirm_super:
        # spec: empty checklist = super admin, explicit confirm required
        raise HTTPException(
            status_code=400,
            detail="No modules selected — tick the confirm checkbox "
                   "to create a SUPER admin",
        )

    u = User(
        role=Role.ADMIN, phone=phone, name=name,
        password_hash=hash_password(password),
        admin_role_name=role_name or None,
        admin_permissions=modules,          # empty = super admin
        is_active=True,
    ).save()
    log_audit(request, admin, action="create", module="users",
              target_id=str(u.id),
              summary=f"Admin '{name}' ({phone}) "
                      f"{'SUPER' if not modules else modules}")
    return u


def update_admin(admin: User, request: Request, admin_id: str, form: dict,
                 form_modules: list, confirm_super: bool) -> User:
    target = _admin_or_404(admin_id)
    name = str(form.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name is required")
    password = str(form.get("password") or "")
    if password and len(password) < PASSWORD_MIN:
        raise HTTPException(status_code=400,
                            detail=f"Password must be at least {PASSWORD_MIN} characters")

    modules = _clean_modules(form_modules)
    if not modules and not confirm_super and target.admin_permissions:
        # super -> restricted change ke liye bhi confirm (galat tick se lockout)
        raise HTTPException(
            status_code=400,
            detail="No modules selected — tick the confirm checkbox",
        )

    target.name = name
    target.admin_role_name = str(form.get("admin_role_name") or "").strip()[:100] or None
    target.admin_permissions = modules
    if password:
        target.password_hash = hash_password(password)
        target.bump_token_version()      # naya password = purane sessions die
    target.save()
    log_audit(request, admin, action="update", module="users",
              target_id=str(target.id),
              summary=f"Admin '{name}' ({target.phone}) -> "
                      f"{'SUPER' if not modules else modules}")
    return target


def toggle_admin(admin: User, request: Request, admin_id: str) -> User:
    target = _admin_or_404(admin_id)
    if str(target.id) == str(admin.id):
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account")
    target.is_active = not target.is_active
    if not target.is_active:
        target.bump_token_version()      # live tokens die (spec kill-switch)
    target.save()
    log_audit(request, admin,
              action="activate" if target.is_active else "deactivate",
              module="users", target_id=str(target.id),
              summary=f"Admin {target.phone} -> is_active={target.is_active}")
    return target
