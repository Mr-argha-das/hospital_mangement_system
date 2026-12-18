"""Phase 5 — har /admin URL ka module mapping + menu + redirect helpers.

RULE (test se cover): `module_for_path` har registered /admin route ke liye
module deta hai — unmapped route = test fail.
"""
from app.core.permissions import ADMIN_MODULES, has_permission, is_super_admin
from app.models.user import User

# ---------------------------------------------------------------- path -> module
# (literal prefix, module) — SABSE LAMBA prefix pehle match hota hai
_PATH_PREFIXES: list[tuple[str, str]] = [
    ("/admin/login", "settings"),            # auth exempt hai perm check se
    ("/admin/logout", "settings"),
    ("/admin/self-registered", "self_registered"),
    ("/admin/blocked-nurses", "blocked_nurses"),
    ("/admin/caretaker", "caretaker"),
    ("/admin/nurses", "nurses"),
    ("/admin/users", "users"),
    ("/admin/billing", "billing"),
    ("/admin/payments", "payments"),
    ("/admin/equipment", "equipment"),
    ("/admin/doctors", "doctors"),
    ("/admin/patients", "patients"),
    ("/admin/visits", "visits"),
    ("/admin/attendance", "attendance"),
    ("/admin/duty", "attendance"),           # Phase 3 API: /admin/duty/live
    ("/admin/salary", "salary"),             # API (POST) + panel (GET)
    ("/admin/consent", "consent"),
    ("/admin/relatives", "relatives"),
    ("/admin/staff", "staff"),
    ("/admin/leads", "leads"),
    ("/admin/medicine", "medicine"),
    ("/admin/sos", "sos"),
    ("/admin/complaints", "complaints"),
    ("/admin/notifications", "notifications"),
    ("/admin/exports", "exports"),
    ("/admin/export", "exports"),               # Excel endpoint /admin/export/excel
    ("/admin/hospital", "hospital"),
    ("/admin/about", "about"),
    ("/admin/settings", "settings"),
    ("/admin", "dashboard"),                 # fallback: root = dashboard
]

# In paths par module-permission check NAHI (login/logout sabko chahiye)
MODULE_EXEMPT_PATHS = {"/admin/login", "/admin/logout"}


def module_for_path(path: str) -> str | None:
    """/admin/... -> module. Non-admin path -> None."""
    if not path.startswith("/admin"):
        return None
    # exact-prefix match, lamba pehle (sorted len desc)
    for prefix, module in sorted(_PATH_PREFIXES, key=lambda x: -len(x[0])):
        if path == prefix or path.startswith(prefix + "/") or path.startswith(prefix + "?"):
            return module
    return "dashboard"  # /admin ke under koi bhi fallback


# ---------------------------------------------------------------- menu
# Sidebar sections — sirf show_in_menu wale + allowed modules dikhte hain
MENU_SECTIONS: list[tuple[str, list[str]]] = [
    ("Main", ["dashboard"]),
    ("People", ["nurses", "caretaker", "self_registered", "blocked_nurses",
                "doctors", "patients", "relatives", "staff"]),
    ("Operations", ["attendance", "visits", "sos", "complaints", "consent",
                    "salary", "billing", "payments", "notifications"]),
    ("Masters", ["hospital", "about", "equipment", "medicine", "leads",
                 "users", "settings", "exports"]),
]

MODULE_LABELS: dict[str, str] = {
    "dashboard": "Dashboard",
    "users": "Admin Users",
    "billing": "Billing",
    "settings": "Settings",
    "hospital": "Hospital",
    "about": "About / Terms",
    "nurses": "Nurses",
    "caretaker": "Caretakers",
    "self_registered": "Self Registered",
    "blocked_nurses": "Blocked Nurses",
    "payments": "Payments",
    "equipment": "Equipment",
    "doctors": "Doctors",
    "patients": "Patients",
    "visits": "Visits",
    "attendance": "Attendance",
    "salary": "Salary",
    "consent": "Consent",
    "relatives": "Relatives",
    "staff": "Staff",
    "leads": "Leads",
    "medicine": "Medicine",
    "sos": "SOS",
    "complaints": "Complaints",
    "notifications": "Notifications",
    "exports": "Exports",
}

MODULE_PATHS: dict[str, str] = {m: f"/admin/{m}" for m in ADMIN_MODULES}
MODULE_PATHS["dashboard"] = "/admin"
# In modules ke routes hyphen use karte hain (group b) — menu links wahi
MODULE_PATHS["self_registered"] = "/admin/self-registered"
MODULE_PATHS["blocked_nurses"] = "/admin/blocked-nurses"


def menu_for(user: User | None) -> list[tuple[str, list[dict]]]:
    """[(section, [{key,label,path}])] — sirf allowed + show_in_menu."""
    if user is None or user.role != "ADMIN":
        return []
    out: list[tuple[str, list[dict]]] = []
    for section, keys in MENU_SECTIONS:
        items = [
            {"key": k, "label": MODULE_LABELS[k], "path": MODULE_PATHS[k]}
            for k in keys
            if has_permission(user, k)
        ]
        if items:
            out.append((section, items))
    return out


def first_allowed_admin_path(user: User) -> str | None:
    """Restricted admin ka pehla allowed page (dashboard nahi mila to)."""
    if is_super_admin(user):
        return "/admin"
    for _section, keys in MENU_SECTIONS:
        for k in keys:
            if has_permission(user, k):
                return MODULE_PATHS[k]
    return None  # koi module hi nahi — 403 page
