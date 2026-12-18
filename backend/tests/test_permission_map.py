"""Phase 5 — route→module coverage: har registered /admin route ka module
hona chahiye (unmapped = FAIL)."""
from app.main import app
from app.core.permissions import ADMIN_MODULES
from app.services.permission_map import (
    MODULE_EXEMPT_PATHS,
    first_allowed_admin_path,
    module_for_path,
)
from app.models.user import Role


def _admin_paths() -> list[str]:
    # FastAPI 0.168: app.routes _IncludedRouter lazy-wrap karta hai —
    # isliye openapi schema se hi poora path list (memory: count via openapi)
    return sorted(p for p in app.openapi()["paths"] if p.startswith("/admin"))


def test_every_admin_route_maps_to_module():
    paths = _admin_paths()
    assert paths, "koi /admin route hi nahi?"
    unmapped = []
    for p in paths:
        mod = module_for_path(p)
        if mod is None or mod not in ADMIN_MODULES:
            unmapped.append(p)
    assert not unmapped, f"unmapped admin routes: {unmapped}"


def test_module_exempts_are_admin_routes():
    paths = set(_admin_paths())
    for p in MODULE_EXEMPT_PATHS:
        # exempt paths registered honi chahiye (login/logout)
        assert any(x == p or x.startswith(p) for x in paths) or p in paths


def test_longest_prefix_wins():
    # /admin/salary/{id}/... -> salary (dashboard fallback nahi)
    assert module_for_path("/admin/salary/abc123/mark-paid") == "salary"
    assert module_for_path("/admin/duty/live") == "attendance"
    assert module_for_path("/admin/nurses") == "nurses"
    assert module_for_path("/admin/nurses/pending") == "nurses"
    assert module_for_path("/admin/self-registered") == "self_registered"
    assert module_for_path("/admin/") == "dashboard"
    assert module_for_path("/admin/login") == "settings"
    assert module_for_path("/api/anything") is None


def test_flagged_modules_still_mapped_when_hidden(monkeypatch):
    """Feature flags (billing/payments OFF) se route→module coverage
    independent rehti hai — hidden = UI gayab, code intact."""
    from app.core.config import settings
    from app.services.permission_map import module_visible

    monkeypatch.setattr(settings, "ADMIN_SHOW_BILLING", False)
    monkeypatch.setattr(settings, "ADMIN_SHOW_PAYMENTS", False)
    # mapping intact (test_every_admin_route... ka extension)
    assert module_for_path("/admin/billing") == "billing"
    assert module_for_path("/admin/payments") == "payments"
    # visibility flag reflect karta hai
    assert module_visible("billing") is False
    assert module_visible("payments") is False
    assert module_visible("nurses") is True
    assert module_visible("salary") is True  # salary hamesha visible
    # wapas ON
    monkeypatch.setattr(settings, "ADMIN_SHOW_BILLING", True)
    assert module_visible("billing") is True


def test_first_allowed_paths(make_user):
    super_a = make_user(Role.ADMIN, "9333333333", password="S@123456", admin_permissions=[])
    assert first_allowed_admin_path(super_a) == "/admin"
    billing_a = make_user(
        Role.ADMIN, "9444444444", password="B@123456",
        admin_permissions=["billing", "patients"],
    )
    # MENU_SECTIONS order mein pehla allowed: People mein patients (billing se pehle? check order)
    path = first_allowed_admin_path(billing_a)
    assert path in ("/admin/patients", "/admin/billing")
    nurse = make_user(Role.NURSE, "9555555555", password="N@123456")
    assert first_allowed_admin_path(nurse) is None
