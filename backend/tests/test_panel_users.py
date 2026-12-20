"""Phase 5 group (f) — users module: admin create (role name + module
checklist, empty = SUPER w/ confirm), edit (password reset + tv bump),
toggle (self-block + token bump), module 403 for restricted admin."""
import re

from app.core.permissions import ADMIN_MODULES
from app.models.audit import AdminAuditLog
from app.models.user import Role, User

ADMIN = ("9000000001", "Admin@12345")


def _csrf_from(html: str) -> str:
    m = re.search(r'name="_csrf" value="([^"]+)"', html)
    assert m, "csrf input not found"
    return m.group(1)


def _auth(client, phone=ADMIN[0], password=ADMIN[1]):
    r = client.get("/admin/login", follow_redirects=False)
    csrf = _csrf_from(r.text)
    r2 = client.post(
        "/admin/login",
        data={"phone": phone, "password": password, "_csrf": csrf},
        follow_redirects=False,
    )
    assert r2.status_code == 302, r2.text
    page = client.get("/admin/")
    assert page.status_code == 200, page.text
    return _csrf_from(page.text)


def test_create_restricted_admin_with_checklist(client):
    csrf = _auth(client)
    # comma-joined modules (service dono values accept karta hai)
    r = client.post(
        "/admin/users/create",
        data={"_csrf": csrf, "name": "Nurse Admin", "phone": "9766000001",
              "password": "Restricted@1", "admin_role_name": "Nurse Manager",
              "modules": "nurses,patients"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    a = User.objects(phone="9766000001").first()
    assert a is not None and a.role == Role.ADMIN
    assert set(a.admin_permissions) == {"nurses", "patients"}
    assert a.admin_role_name == "Nurse Manager"
    assert AdminAuditLog.objects(action="create", module="users").count() == 1

    page = client.get("/admin/users")
    assert "Nurse Admin" in page.text and "2 modules" in page.text

    # restricted admin: users module par 403
    client.post("/admin/logout", data={"_csrf": csrf}, follow_redirects=False)
    _auth(client, "9766000001", "Restricted@1")
    r2 = client.get("/admin/users", headers={"Accept": "text/html"},
                    follow_redirects=False)
    assert r2.status_code == 403 and "Access Denied" in r2.text


def test_empty_checklist_requires_confirm_super(client):
    csrf = _auth(client)
    r = client.post(
        "/admin/users/create",
        data={"_csrf": csrf, "name": "Almost Super", "phone": "9766000002",
              "password": "Almost@123", "admin_role_name": ""},
        follow_redirects=False,
    )
    assert r.status_code == 400           # confirm missing
    assert User.objects(phone="9766000002").count() == 0

    r2 = client.post(
        "/admin/users/create",
        data={"_csrf": csrf, "name": "Real Super", "phone": "9766000003",
              "password": "Super@1234", "admin_role_name": "Owner",
              "confirm_super": "1"},
        follow_redirects=False,
    )
    assert r2.status_code == 302, r2.text
    a = User.objects(phone="9766000003").first()
    assert a.admin_permissions == []       # khali = super
    audit = AdminAuditLog.objects(action="create", module="users",
                                  target_id=str(a.id)).first()
    assert audit and "SUPER" in audit.summary


def test_create_admin_validation(client):
    csrf = _auth(client)
    # chhota password
    assert client.post(
        "/admin/users/create",
        data={"_csrf": csrf, "name": "X", "phone": "9766000004",
              "password": "short", "confirm_super": "1"},
        follow_redirects=False,
    ).status_code == 400
    # duplicate admin phone (seeded super admin)
    assert client.post(
        "/admin/users/create",
        data={"_csrf": csrf, "name": "Dup", "phone": ADMIN[0],
              "password": "Dup@12345", "confirm_super": "1"},
        follow_redirects=False,
    ).status_code == 409
    # bad phone
    assert client.post(
        "/admin/users/create",
        data={"_csrf": csrf, "name": "X", "phone": "12345",
              "password": "LongEnough1", "confirm_super": "1"},
        follow_redirects=False,
    ).status_code == 400


def test_edit_admin_password_reset_bumps_token(client):
    csrf = _auth(client)
    r = client.post(
        "/admin/users/create",
        data={"_csrf": csrf, "name": "Edit Admin", "phone": "9766000005",
              "password": "Original@1", "admin_role_name": "",
              "modules": "billing"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    a = User.objects(phone="9766000005").first()
    old_tv = a.token_version

    # edit: modules change + naya password -> token bump
    r2 = client.post(
        f"/admin/users/{a.id}/update",
        data={"_csrf": csrf, "name": "Edit Admin 2", "phone": a.phone,
              "password": "NewPass@123", "admin_role_name": "Billing Head",
              "modules": "billing,payments"},
        follow_redirects=False,
    )
    assert r2.status_code == 302, r2.text
    a.reload()
    assert a.name == "Edit Admin 2"
    assert set(a.admin_permissions) == {"billing", "payments"}
    assert a.token_version == old_tv + 1          # purane session die

    # blank password edit -> tv unchanged
    tv2 = a.token_version
    client.post(
        f"/admin/users/{a.id}/update",
        data={"_csrf": csrf, "name": "Edit Admin 3", "phone": a.phone,
              "password": "", "admin_role_name": "Billing Head",
              "modules": "billing"},
        follow_redirects=False,
    )
    a.reload()
    assert a.token_version == tv2


def test_toggle_admin_self_block_and_token_bump(client):
    csrf = _auth(client)
    r = client.post(
        "/admin/users/create",
        data={"_csrf": csrf, "name": "Toggle Admin", "phone": "9766000006",
              "password": "Toggle@123", "modules": "billing"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    a = User.objects(phone="9766000006").first()

    # khud ko deactivate -> 400
    me = User.objects(phone=ADMIN[0]).first()
    r2 = client.post(f"/admin/users/{me.id}/toggle",
                     data={"_csrf": csrf}, follow_redirects=False)
    assert r2.status_code == 400

    # doosre admin ko deactivate -> tv bump + audit
    tv = a.token_version
    r3 = client.post(f"/admin/users/{a.id}/toggle",
                     data={"_csrf": csrf}, follow_redirects=False)
    assert r3.status_code == 302, r3.text
    a.reload()
    assert a.is_active is False
    assert a.token_version == tv + 1
    assert AdminAuditLog.objects(action="deactivate",
                                 module="users").count() == 1

    # wapas activate
    client.post(f"/admin/users/{a.id}/toggle",
                data={"_csrf": csrf}, follow_redirects=False)
    a.reload()
    assert a.is_active is True


def test_users_page_renders_checklist(client):
    """Page par 26 module checkboxes + confirm_super dikhte hain."""
    csrf = _auth(client)
    page = client.get("/admin/users")
    assert page.status_code == 200
    for key in ADMIN_MODULES:
        assert f'name="modules" value="{key}"' in page.text
    assert 'name="confirm_super"' in page.text
    assert page.text.count('name="modules"') >= 26
