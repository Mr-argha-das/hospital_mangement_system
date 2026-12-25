"""Phase 5 group (a) — panel auth: cookie session, CSRF, rate limit, audit,
security headers, restricted-admin redirect. Sab offline TestClient se."""
import re

from app.models.audit import AdminAuditLog
from app.models.user import Role, User
from app.core.security import hash_password

ADMIN_PHONE = "9000000001"
ADMIN_PASS = "Admin@12345"


def _csrf_from(html: str) -> str:
    m = re.search(r'name="_csrf" value="([^"]+)"', html)
    assert m, "csrf hidden input not found"
    return m.group(1)


def _get_login_csrf(client) -> str:
    r = client.get("/admin/login", follow_redirects=False)
    assert r.status_code == 200, r.text
    assert 'name="phone"' in r.text  # form rendered
    return _csrf_from(r.text)


def _login(client, phone=ADMIN_PHONE, password=ADMIN_PASS):
    csrf = _get_login_csrf(client)
    return client.post(
        "/admin/login",
        data={"phone": phone, "password": password, "_csrf": csrf},
        follow_redirects=False,
    )


def _session_csrf(client) -> str:
    """Logged-in page ke logout form se current csrf."""
    r = client.get("/admin/")
    assert r.status_code == 200, r.text
    return _csrf_from(r.text)


# ---------------------------------------------------------------- login
def test_admin_login_displays_bundled_wecare_logo(client):
    page = client.get("/admin/login")
    assert page.status_code == 200
    assert 'src="/static/brand/wecare_logo.jpg"' in page.text
    logo = client.get("/static/brand/wecare_logo.jpg")
    assert logo.status_code == 200
    assert logo.headers["content-type"] == "image/jpeg"


def test_login_success_sets_httponly_cookie(client):
    r = _login(client)
    assert r.status_code == 302, r.text
    assert r.headers["location"] == "/admin"
    cookies = r.headers.get_list("set-cookie")
    token = [c for c in cookies if c.startswith("wecare_admin=")]
    assert token, "token cookie not set"
    assert "httponly" in token[0].lower()
    assert "samesite=lax" in token[0].lower()
    csrf = [c for c in cookies if c.startswith("wecare_csrf=")]
    assert csrf and "httponly" not in csrf[0].lower()  # JS ko chahiye (double-submit)


def test_login_wrong_password_error(client):
    r = _login(client, password="wrong-pass")
    assert r.status_code == 401
    assert "Invalid phone or password" in r.text


def test_login_sixth_attempt_rate_limited(client):
    """5 failed -> 6th attempt (sahi password ke saath bhi) 429."""
    for i in range(5):
        r = _login(client, password=f"bad-{i}")
        assert r.status_code == 401, r.text
    r = _login(client)  # sahi password par bhi block
    assert r.status_code == 429
    assert "Too many attempts" in r.text


def test_non_admin_cannot_login(client, make_nurse):
    make_nurse()  # phone 9999999999, role NURSE
    r = _login(client, phone="9999999999", password="Nurse@1234")
    assert r.status_code == 403
    assert "for administrators only" in r.text


def test_nurse_cookie_rejected_even_with_valid_jwt(client, make_nurse, api_login):
    """App ka Bearer JWT cookie mein daal kar panel access NAHI (role check)."""
    make_nurse()
    token = api_login("9999999999", "Nurse@1234")["Authorization"].split()[1]
    client.cookies.set("wecare_admin", token, path="/admin")
    r = client.get("/admin/", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/admin/login"


# ---------------------------------------------------------------- CSRF
def test_post_without_csrf_403(client):
    r = client.post("/admin/logout", follow_redirects=False)
    assert r.status_code == 403


def test_post_with_wrong_csrf_403(client):
    _get_login_csrf(client)  # cookie set
    r = client.post(
        "/admin/login",
        data={"phone": ADMIN_PHONE, "password": ADMIN_PASS, "_csrf": "tampered"},
        follow_redirects=False,
    )
    assert r.status_code == 403


# ---------------------------------------------------------------- pages
def test_dashboard_requires_login(client):
    r = client.get("/admin/", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/admin/login"


def test_dashboard_renders_with_counts_and_headers(client):
    assert _login(client).status_code == 302
    r = client.get("/admin/")
    assert r.status_code == 200, r.text
    assert "Dashboard" in r.text
    assert "Active Nurses" in r.text and "Open SOS" in r.text
    # security headers
    assert r.headers["x-frame-options"] == "DENY"
    assert "content-security-policy" in r.headers
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    # topbar: admin name + logout
    assert "Logout" in r.text


def test_login_writes_audit_row(client):
    _login(client)
    row = AdminAuditLog.objects(action="login").first()
    assert row is not None
    assert row.module == "settings"
    assert row.admin.phone == ADMIN_PHONE
    assert row.ip  # testclient ip


def test_logout_clears_cookie_and_bumps_token_version(client, api_login):
    _login(client)
    old_token = None
    for c in client.cookies.jar:
        if c.name == "wecare_admin":
            old_token = c.value
    assert old_token

    csrf = _session_csrf(client)
    r = client.post("/admin/logout", data={"_csrf": csrf}, follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/admin/login"

    admin = User.objects(phone=ADMIN_PHONE).first()
    assert int(admin.token_version) == 1  # kill-switch bumped

    # purana token ab kaam NAHI karta
    client.cookies.clear()
    client.cookies.set("wecare_admin", old_token, path="/admin")
    r2 = client.get("/admin/", follow_redirects=False)
    assert r2.status_code == 302
    assert r2.headers["location"] == "/admin/login"


def test_restricted_admin_redirects_to_first_allowed(client, make_user):
    """Dashboard allowed nahi -> login bhi first_allowed par, GET /admin bhi."""
    make_user(
        Role.ADMIN, "9111111111", password="Restricted@1",
        name="Billing Admin", admin_permissions=["billing"],
    )
    r = _login(client, phone="9111111111", password="Restricted@1")
    assert r.status_code == 302
    assert r.headers["location"] == "/admin/billing"  # dashboard nahi, billing

    # /admin (dashboard) par bhi wahi redirect — 403 page nahi
    r2 = client.get("/admin/", follow_redirects=False)
    assert r2.status_code == 302
    assert r2.headers["location"] == "/admin/billing"


def test_restricted_admin_menu_only_allowed(client, make_user):
    """Sidebar mein sirf allowed modules."""
    make_user(
        Role.ADMIN, "9222222222", password="Restricted@1",
        name="Ops Admin", admin_permissions=["dashboard", "billing"],
    )
    r = _login(client, phone="9222222222", password="Restricted@1")
    assert r.status_code == 302
    page = client.get("/admin/")
    assert page.status_code == 200
    # sirf SIDEBAR scope (dashboard stat-cards alag se links dikha sakte hain)
    assert "<aside" in page.text
    sidebar = page.text.split("<aside", 1)[1].split("</aside>", 1)[0]
    assert "Billing" in sidebar            # allowed dikhta hai
    assert "Nurses" not in sidebar         # forbidden nahi
    assert "Attendance" not in sidebar
    assert "Medicine" not in sidebar
