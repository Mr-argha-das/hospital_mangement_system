"""Feature flags ADMIN_SHOW_BILLING / ADMIN_SHOW_PAYMENTS (default false).

conftest env se TRUE set karta hai (billing/payments coverage maintained) —
ye tests OFF-state verify karte hain via monkeypatch (settings instance):
sidebar hide, direct URL styled-404, dashboard money KPI gayab; flag true
sab restore karta hai. Code kabhi delete nahi hota.
"""
import re

from app.core.config import settings
from app.models.user import Role
from app.services.permission_map import module_for_path, module_visible

ADMIN_PHONE = "9000000001"
ADMIN_PASS = "Admin@12345"


def _csrf_from(html: str) -> str:
    m = re.search(r'name="_csrf" value="([^"]+)"', html)
    assert m, "csrf hidden input nahi mila"
    return m.group(1)


def _login(client) -> str:
    r = client.get("/admin/login")
    csrf = _csrf_from(r.text)
    client.post(
        "/admin/login",
        data={"phone": ADMIN_PHONE, "password": ADMIN_PASS, "_csrf": csrf},
        follow_redirects=False,
    )
    page = client.get("/admin/")
    assert page.status_code == 200, page.text
    return _csrf_from(page.text)


def _sidebar(page_text: str) -> str:
    assert "<aside" in page_text
    return page_text.split("<aside", 1)[1].split("</aside>", 1)[0]


def test_flag_off_hides_billing_everywhere(client, monkeypatch):
    """OFF: sidebar se gayab, direct URL styled 404, dashboard money KPI gayab."""
    _login(client)

    # --- flag ON (conftest default): sab visible ---
    assert settings.ADMIN_SHOW_BILLING is True
    page = client.get("/admin/billing")
    assert page.status_code == 200, page.text
    assert "Billing" in _sidebar(page.text)

    dash_on = client.get("/admin/")
    assert "Unpaid bills" in dash_on.text  # money KPI flag ON par

    # --- flag OFF ---
    monkeypatch.setattr(settings, "ADMIN_SHOW_BILLING", False)
    assert not module_visible("billing")

    # direct URL -> styled 404 (browser: HTML accept)
    r = client.get("/admin/billing", headers={"Accept": "text/html"})
    assert r.status_code == 404
    assert "Page Not Found" in r.text
    assert "error-code" in r.text  # styled page, raw JSON nahi

    # API client (non-HTML accept) -> JSON 404
    r2 = client.get("/admin/billing")
    assert r2.status_code == 404
    assert r2.json()["detail"] == "Page not found"

    # POST actions bhi 404 (code intact, URL gayab)
    csrf = _login(client)
    r3 = client.post(
        "/admin/billing/generate",
        data={"_csrf": csrf},
        follow_redirects=False,
    )
    assert r3.status_code == 404

    # sidebar + dashboard dono se gayab
    dash_off = client.get("/admin/")
    assert dash_off.status_code == 200
    assert "Billing" not in _sidebar(dash_off.text)
    assert "Unpaid bills" not in dash_off.text


def test_flag_on_restores_billing(client, monkeypatch):
    """ON: sidebar + URL + dashboard KPI wapas."""
    monkeypatch.setattr(settings, "ADMIN_SHOW_BILLING", True)
    _login(client)
    page = client.get("/admin/billing")
    assert page.status_code == 200
    assert "Billing" in _sidebar(page.text)
    dash = client.get("/admin/")
    assert "Unpaid bills" in dash.text


def test_flag_off_hides_payments(client, monkeypatch):
    _login(client)
    monkeypatch.setattr(settings, "ADMIN_SHOW_PAYMENTS", False)
    r = client.get("/admin/payments", headers={"Accept": "text/html"})
    assert r.status_code == 404
    assert "Page Not Found" in r.text
    dash = client.get("/admin/")
    assert "Payments" not in _sidebar(dash.text)

    monkeypatch.setattr(settings, "ADMIN_SHOW_PAYMENTS", True)
    r2 = client.get("/admin/payments")
    assert r2.status_code == 200
    assert "Payments" in _sidebar(r2.text)


def test_billing_only_admin_flag_off_gets_403_not_404_loop(client, make_user, monkeypatch):
    """Flag off: billing-only admin ka first_allowed billing skip karta hai
    -> dashboard 403 (accessible module hi nahi), 404 loop nahi."""
    make_user(
        Role.ADMIN, "9666666666", password="Restricted@1",
        name="Billing Only", admin_permissions=["billing"],
    )
    monkeypatch.setattr(settings, "ADMIN_SHOW_BILLING", False)
    r = client.get("/admin/login")
    csrf = _csrf_from(r.text)
    r2 = client.post(
        "/admin/login",
        data={"phone": "9666666666", "password": "Restricted@1", "_csrf": csrf},
        follow_redirects=False,
    )
    assert r2.status_code == 302
    # first_allowed billing skip karta hai -> "/admin" fallback -> 403 page
    assert r2.headers["location"] == "/admin"
    r3 = client.get("/admin/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert r3.status_code == 403
    assert "Access Denied" in r3.text


def test_hidden_module_routes_still_mapped():
    """Spec: hidden modules ki coverage rehti hai — route→module mapping
    flag se independent hai (code delete nahi hua)."""
    assert module_for_path("/admin/billing") == "billing"
    assert module_for_path("/admin/billing/pdf/xyz") == "billing"
    assert module_for_path("/admin/billing/xyz/mark-paid") == "billing"
    assert module_for_path("/admin/payments") == "payments"
    assert module_for_path("/admin/payments/xyz/settle") == "payments"
    # salary module hamesha visible (flag se independent)
    assert module_visible("salary") is True


def test_search_endpoint_respects_permissions(client, make_user):
    """Palette JSON search — logged-in admin; results uske permissions se."""
    _login(client)
    # super admin: search works (min 2 chars)
    r = client.get("/admin/api/search", params={"q": "Nur"})
    assert r.status_code == 200
    assert "results" in r.json()

    # kam se kam 2 chars ke bina empty
    r0 = client.get("/admin/api/search", params={"q": "a"})
    assert r0.json() == {"results": []}


def test_dashboard_range_param(client):
    """Range selector Today/7/30 — teeno render, koi 500 nahi."""
    _login(client)
    for rng in ("today", "7", "30", "bogus"):
        r = client.get("/admin/", params={"range": rng})
        assert r.status_code == 200, f"range={rng}: {r.text[:200]}"
