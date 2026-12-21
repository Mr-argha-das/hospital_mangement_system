"""Auth flow tests: default admin, password login, OTP, kill-switch, block/unblock, delete."""
from datetime import timedelta

from mongoengine.errors import NotUniqueError

from app.core.config import settings
from app.core.security import create_access_token
from app.models.user import User, utcnow

ADMIN_PHONE = settings.DEFAULT_ADMIN_PHONE
ADMIN_PASSWORD = settings.DEFAULT_ADMIN_PASSWORD


# ------------------------------------------------------------ health + boot
def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_default_admin_seeded_and_can_login(client, api_login):
    # ensure_default_admin() ne boot par env se admin bana diya (hashed password)
    admin = User.objects(phone=ADMIN_PHONE).first()
    assert admin is not None
    assert admin.role == "ADMIN"
    assert admin.admin_permissions == []          # khali list = super admin
    assert ADMIN_PASSWORD not in (admin.password_hash or "")

    headers = api_login(ADMIN_PHONE, ADMIN_PASSWORD)
    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    body = me.json()
    assert body["role"] == "ADMIN"
    assert body["phone"] == ADMIN_PHONE
    assert "password_hash" not in body            # hash kabhi response mein nahi


# ------------------------------------------------------------ password login
def test_login_wrong_password_401(client):
    r = client.post(
        "/auth/login-password",
        json={"phone": ADMIN_PHONE, "password": "wrong-password-1"},
    )
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid phone or password"


def test_login_unknown_phone_401_same_message(client):
    r1 = client.post(
        "/auth/login-password",
        json={"phone": "7777777777", "password": "whatever-123"},
    )
    r2 = client.post(
        "/auth/login-password",
        json={"phone": ADMIN_PHONE, "password": "wrong-password-1"},
    )
    assert r1.status_code == r2.status_code == 401
    assert r1.json()["detail"] == r2.json()["detail"]  # enumeration nahi


def test_login_blocked_user_403(client, make_user):
    make_user("NURSE", "9999999999", password="Nurse@1234", is_active=False)
    r = client.post(
        "/auth/login-password",
        json={"phone": "9999999999", "password": "Nurse@1234"},
    )
    assert r.status_code == 403
    assert "blocked" in r.json()["detail"]


# ------------------------------------------------------------ OTP flow
def test_otp_full_flow(client, make_user):
    make_user("NURSE", "9999999999")
    # Phone input normalise hokar jaata hai
    r = client.post("/auth/send-otp", json={"phone": "+91 99999-99999"})
    assert r.status_code == 200
    # Actual OTP value kabhi response mein nahi
    assert settings.TEST_OTP not in r.text
    assert "123456" not in r.json()["detail"]

    # Test phone ke liye env wala fixed OTP chalta hai
    r = client.post(
        "/auth/verify-otp",
        json={"phone": "9999999999", "otp": settings.TEST_OTP},
    )
    assert r.status_code == 200
    token = r.json()["access_token"]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["role"] == "NURSE"

    # OTP ek-baar-use: dobara verify nahi hoga
    r = client.post(
        "/auth/verify-otp",
        json={"phone": "9999999999", "otp": settings.TEST_OTP},
    )
    assert r.status_code == 400


def test_reset_password_uses_and_consumes_otp(client, make_user):
    from app.core.security import verify_password

    user = make_user("PATIENT", "8888888888", password="OldPass@123")
    assert client.post("/auth/send-otp", json={"phone": user.phone}).status_code == 200
    response = client.post(
        "/auth/reset-password",
        json={"phone": user.phone, "otp": settings.TEST_OTP, "new_password": "NewPass@123"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["user"]["role"] == "PATIENT"
    user.reload()
    assert verify_password("NewPass@123", user.password_hash)
    assert user.otp_code is None and user.otp_expires is None
    assert client.post(
        "/auth/reset-password",
        json={"phone": user.phone, "otp": settings.TEST_OTP, "new_password": "AnotherPass@123"},
    ).status_code == 400
    assert client.post(
        "/auth/login-password",
        json={"phone": user.phone, "password": "OldPass@123"},
    ).status_code == 401


def test_send_otp_unknown_phone_404(client):
    r = client.post("/auth/send-otp", json={"phone": "7777777777"})
    assert r.status_code == 404


def test_verify_otp_wrong_code_400(client, make_user):
    make_user("NURSE", "9999999999")
    client.post("/auth/send-otp", json={"phone": "9999999999"})
    r = client.post("/auth/verify-otp", json={"phone": "9999999999", "otp": "000000"})
    assert r.status_code == 400


def test_verify_otp_expired_400(client, make_user):
    make_user("NURSE", "9999999999")
    client.post("/auth/send-otp", json={"phone": "9999999999"})
    # Expiry aage kheench do (simulated time travel)
    user = User.objects(phone="9999999999").first()
    user.otp_expires = utcnow() - timedelta(minutes=1)
    user.save()
    r = client.post(
        "/auth/verify-otp",
        json={"phone": "9999999999", "otp": settings.TEST_OTP},
    )
    assert r.status_code == 400


def test_send_otp_blocked_user_403(client, make_user):
    make_user("NURSE", "9999999999", is_active=False)
    r = client.post("/auth/send-otp", json={"phone": "9999999999"})
    assert r.status_code == 403


# ------------------------------------------------------------ token guards
def test_me_requires_token(client):
    assert client.get("/auth/me").status_code == 401


def test_me_garbage_token_401(client):
    r = client.get("/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401


def test_logout_revokes_token_everywhere(client, make_user, api_login):
    make_user("DOCTOR", "8888888888", password="Doc@12345")
    headers = api_login("8888888888", "Doc@12345")

    r = client.post("/auth/logout", headers=headers)
    assert r.status_code == 200
    # Kill-switch: purana token ab dead
    assert client.get("/auth/me", headers=headers).status_code == 401
    # Dobara login se naya session ban jata hai
    api_login("8888888888", "Doc@12345")


def test_token_version_mismatch_401(client, make_user):
    user = make_user("NURSE", "9999999999")
    token = create_access_token(user)  # tv=0 wala token
    user.bump_token_version()          # kill-switch trip
    user.save()
    r = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Token has been revoked"


def test_update_password_kills_old_tokens(client, api_login):
    headers = api_login(ADMIN_PHONE, ADMIN_PASSWORD)
    r = client.post(
        "/auth/update-password",
        headers=headers,
        json={"old_password": ADMIN_PASSWORD, "new_password": "NewPass@12345"},
    )
    assert r.status_code == 200
    new_token = r.json()["access_token"]

    # Purana token dead (tv bump), naya token chal raha hai
    assert client.get("/auth/me", headers=headers).status_code == 401
    new_headers = {"Authorization": f"Bearer {new_token}"}
    assert client.get("/auth/me", headers=new_headers).status_code == 200

    # Purana password nahi chalta, naya chalta hai
    r = client.post(
        "/auth/login-password",
        json={"phone": ADMIN_PHONE, "password": ADMIN_PASSWORD},
    )
    assert r.status_code == 401
    r = client.post(
        "/auth/login-password",
        json={"phone": ADMIN_PHONE, "password": "NewPass@12345"},
    )
    assert r.status_code == 200


def test_update_password_wrong_old_400(client, api_login):
    headers = api_login(ADMIN_PHONE, ADMIN_PASSWORD)
    r = client.post(
        "/auth/update-password",
        headers=headers,
        json={"old_password": "totally-wrong-1", "new_password": "NewPass@12345"},
    )
    assert r.status_code == 400


def test_update_password_short_new_422(client, api_login):
    headers = api_login(ADMIN_PHONE, ADMIN_PASSWORD)
    r = client.post(
        "/auth/update-password",
        headers=headers,
        json={"old_password": ADMIN_PASSWORD, "new_password": "short"},
    )
    assert r.status_code == 422  # pydantic validation


# ------------------------------------------------------------ delete + block
def test_delete_account_soft_deletes(client, make_user, api_login):
    make_user("PATIENT", "8888888888", password="Patient@123")
    headers = api_login("8888888888", "Patient@123")

    r = client.post("/auth/delete-account", headers=headers)
    assert r.status_code == 200

    # Token dead + login blocked + record soft-deleted (phone unique rehti hai)
    assert client.get("/auth/me", headers=headers).status_code == 401
    r = client.post(
        "/auth/login-password",
        json={"phone": "8888888888", "password": "Patient@123"},
    )
    assert r.status_code == 403
    user = User.objects(phone="8888888888").first()
    assert user.is_active is False
    assert user.deleted_at is not None


def test_block_unblock_flow(client, make_user, api_login):
    make_user("NURSE", "9999999999", password="Nurse@1234")
    admin_headers = api_login(ADMIN_PHONE, ADMIN_PASSWORD)
    nurse_headers = api_login("9999999999", "Nurse@1234")
    nurse = User.objects(phone="9999999999").first()

    # Block -> nurse ke saare tokens die
    r = client.post(f"/auth/admin/users/{nurse.id}/block", headers=admin_headers)
    assert r.status_code == 200
    assert client.get("/auth/me", headers=nurse_headers).status_code == 401

    # Unblock -> account wapas active, par purana token tab bhi dead (tv bump rehta hai)
    r = client.post(f"/auth/admin/users/{nurse.id}/unblock", headers=admin_headers)
    assert r.status_code == 200
    assert client.get("/auth/me", headers=nurse_headers).status_code == 401

    # Fresh login se wapas chal jata hai
    api_login("9999999999", "Nurse@1234")


def test_admin_cannot_block_self(client, api_login):
    admin = User.objects(phone=ADMIN_PHONE).first()
    headers = api_login(ADMIN_PHONE, ADMIN_PASSWORD)
    r = client.post(f"/auth/admin/users/{admin.id}/block", headers=headers)
    assert r.status_code == 400


def test_block_unknown_user_404(client, api_login):
    headers = api_login(ADMIN_PHONE, ADMIN_PASSWORD)
    r = client.post(
        "/auth/admin/users/507f1f77bcf86cd799439011/block", headers=headers
    )
    assert r.status_code == 404


def test_duplicate_phone_rejected(make_user):
    make_user("NURSE", "9999999999")
    try:
        make_user("PATIENT", "9999999999")
        raised = False
    except NotUniqueError:
        raised = True
    assert raised, "phone unique hona chahiye (unique index)"
