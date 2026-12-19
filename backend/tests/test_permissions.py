"""Permission tests: 27-module system (Phase 6: +imports), super-admin rule, API guards."""
from types import SimpleNamespace

from app.core.permissions import ADMIN_MODULES, has_permission, is_super_admin


# ------------------------------------------------------------ unit
def test_exactly_27_unique_modules():
    assert len(ADMIN_MODULES) == 27
    assert len(set(ADMIN_MODULES)) == 27
    assert "imports" in ADMIN_MODULES


def test_super_admin_rule():
    super_admin = SimpleNamespace(role="ADMIN", admin_permissions=[])
    restricted = SimpleNamespace(role="ADMIN", admin_permissions=["users", "billing"])
    nurse = SimpleNamespace(role="NURSE", admin_permissions=[])

    # Rule 5: ADMIN + khali list = full access
    assert is_super_admin(super_admin)
    assert has_permission(super_admin, "users")
    assert has_permission(super_admin, "exports")
    assert all(has_permission(super_admin, m) for m in ADMIN_MODULES)

    # Bhari list = sirf wahi modules
    assert not is_super_admin(restricted)
    assert has_permission(restricted, "users")
    assert has_permission(restricted, "billing")
    assert not has_permission(restricted, "salary")
    assert not has_permission(restricted, "sos")

    # Non-admin ko koi module nahi
    assert not is_super_admin(nurse)
    assert not has_permission(nurse, "users")

    # Unknown module hamesha False
    assert not has_permission(super_admin, "unknown-module")


# ------------------------------------------------------------ API guards
def test_restricted_admin_without_users_permission_is_403(client, make_user, api_login):
    restricted = make_user(
        "ADMIN",
        "7777777777",
        password="Admin@999",
        admin_permissions=["billing"],
        admin_role_name="Billing Admin",
    )
    target = make_user("NURSE", "9999999999")
    headers = api_login("7777777777", "Admin@999")

    r = client.post(f"/auth/admin/users/{target.id}/block", headers=headers)
    assert r.status_code == 403
    assert r.json()["detail"] == "Permission denied"
    # target block nahi hua
    target.reload()
    assert target.is_active is True
    assert target.token_version == 0


def test_super_admin_can_block(client, make_user, api_login):
    target = make_user("NURSE", "9999999999")
    headers = api_login("9000000001", "Admin@12345")  # default super admin
    r = client.post(f"/auth/admin/users/{target.id}/block", headers=headers)
    assert r.status_code == 200
    target.reload()
    assert target.is_active is False
    assert target.token_version == 1  # kill-switch trip


def test_nurse_cannot_block(client, make_user, api_login):
    make_user("NURSE", "9999999999", password="Nurse@1234")
    target = make_user("PATIENT", "8888888888")
    headers = api_login("9999999999", "Nurse@1234")
    r = client.post(f"/auth/admin/users/{target.id}/block", headers=headers)
    assert r.status_code == 403


def test_permissions_endpoint(client, make_user, api_login):
    # Super admin: sab 27 allowed
    headers = api_login("9000000001", "Admin@12345")
    r = client.get("/auth/permissions", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["super_admin"] is True
    assert len(body["modules"]) == 27
    assert body["allowed"] == ADMIN_MODULES

    # Restricted admin: sirf apne modules
    restricted = make_user(
        "ADMIN", "7777777777", password="Admin@999", admin_permissions=["billing", "exports"]
    )
    r = client.get("/auth/permissions", headers=api_login("7777777777", "Admin@999"))
    assert r.status_code == 200
    assert r.json()["super_admin"] is False
    assert sorted(r.json()["allowed"]) == ["billing", "exports"]

    # Non-admin: 403
    make_user("NURSE", "9999999999", password="Nurse@1234")
    r = client.get("/auth/permissions", headers=api_login("9999999999", "Nurse@1234"))
    assert r.status_code == 403
