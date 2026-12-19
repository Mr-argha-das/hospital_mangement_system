"""26 admin permission modules + super-admin rule.

Rule 5: role == ADMIN aur admin_permissions KHALI -> full access (super admin).
Bhari hui list -> sirf wahi modules jinhe list mein rakha gaya hai.
Non-ADMIN roles ke paas koi admin module permission nahi.
"""
from typing import Any

ROLE_ADMIN = "ADMIN"

# Admin panel ke 26 modules — yahi list middleware aur UI dono use karte hain
ADMIN_MODULES: list[str] = [
    "dashboard",
    "users",
    "billing",
    "settings",
    "hospital",
    "about",
    "nurses",
    "caretaker",
    "self_registered",
    "blocked_nurses",
    "payments",
    "equipment",
    "doctors",
    "patients",
    "visits",
    "attendance",
    "salary",
    "consent",
    "relatives",
    "staff",
    "leads",
    "medicine",
    "sos",
    "complaints",
    "notifications",
    "exports",
    "imports",
]


def is_super_admin(user: Any) -> bool:
    if getattr(user, "role", None) != ROLE_ADMIN:
        return False
    perms = getattr(user, "admin_permissions", None) or []
    return len(perms) == 0


def has_permission(user: Any, module: str) -> bool:
    if module not in ADMIN_MODULES:
        return False
    if getattr(user, "role", None) != ROLE_ADMIN:
        return False
    if is_super_admin(user):
        return True
    return module in (user.admin_permissions or [])
