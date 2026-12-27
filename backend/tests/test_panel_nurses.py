"""Phase 5 group (b) — nurse panel: lists/pagination, approve/reject+audit,
block (tv bump), face reset, duty assign (₹→paise), doc proxy, 403 module page."""
import re

from app.core.security import hash_password, verify_password
from app.models.audit import AdminAuditLog
from app.models.nurse import NurseDuty, NurseFaceTemplate, NurseProfile
from app.models.user import Role, User
from app.services.nurse_service import utcnow

ADMIN = ("9000000001", "Admin@12345")


def _csrf_from(html: str) -> str:
    m = re.search(r'name="_csrf" value="([^"]+)"', html)
    assert m, "csrf input not found"
    return m.group(1)


def _panel_login(client, phone=ADMIN[0], password=ADMIN[1]):
    r = client.get("/admin/login", follow_redirects=False)
    csrf = _csrf_from(r.text)
    return client.post(
        "/admin/login",
        data={"phone": phone, "password": password, "_csrf": csrf},
        follow_redirects=False,
    )


def _auth(client):
    """Login karke (session cookie) + page ka csrf token do."""
    assert _panel_login(client).status_code == 302
    page = client.get("/admin/")
    assert page.status_code == 200, page.text
    return _csrf_from(page.text)


def _make_nurse_row(phone, name="Nurse X", status="PENDING", active=True):
    user = User(
        role=Role.NURSE, phone=phone, name=name, is_active=active,
        password_hash=hash_password("Nurse@1234"),
    ).save()
    profile = NurseProfile(user=user, verification_status=status).save()
    return user, profile


# ---------------------------------------------------------------- lists
def test_nurse_list_pagination_max_page_size(client):
    """Default 25, page_size cap 100 — koi page unbounded nahi."""
    csrf = _auth(client)
    for i in range(30):
        _make_nurse_row(f"98{100000 + i}", name=f"Nurse {i}")
    r = client.get("/admin/nurses")
    assert r.status_code == 200
    assert r.text.count('href="/admin/nurses/') == 25  # default page = 25 rows
    r2 = client.get("/admin/nurses", params={"page": 2, "page_size": 10})
    assert r2.status_code == 200
    assert r2.text.count('href="/admin/nurses/') == 10
    r3 = client.get("/admin/nurses", params={"page_size": 500})
    assert "Page 1 / 1" in r3.text or "page" in r3.text  # capped at 100 -> 30 rows
    assert r3.text.count('href="/admin/nurses/') == 30
    assert csrf  # session valid


def test_nurse_list_search_filter(client):
    _auth(client)
    _make_nurse_row("9811111111", name="Rani Care")
    _make_nurse_row("9822222222", name="Suresh Other")
    r = client.get("/admin/nurses", params={"q": "Rani"})
    assert "9811111111" in r.text
    assert "9822222222" not in r.text
    r2 = client.get("/admin/nurses", params={"status": "PENDING"})
    assert "9811111111" in r2.text


def test_pending_and_blocked_and_caretaker_lists(client):
    _auth(client)
    _make_nurse_row("9810000001", status="PENDING")
    _make_nurse_row("9810000002", status="APPROVED")
    _make_nurse_row("9810000003", status="APPROVED", active=False)

    pending = client.get("/admin/self-registered")
    assert "9810000001" in pending.text and "9810000002" not in pending.text

    blocked = client.get("/admin/blocked-nurses")
    assert "9810000003" in blocked.text and "9810000001" not in blocked.text


def test_caretaker_list_shows_caretaker_duty_nurses(client, make_patient):
    _auth(client)
    nurse, _ = _make_nurse_row("9810000010", status="APPROVED")
    other, _ = _make_nurse_row("9810000011", status="APPROVED")
    _, patient = make_patient()
    NurseDuty(
        nurse=nurse, patient=patient, duty_type="10HR", shift="DAY",
        care_role="CARETAKER", price_perday=40000, duration_days=30,
        is_active=True, duty_start=utcnow(),
    ).save()

    r = client.get("/admin/caretaker")
    assert r.status_code == 200
    assert "9810000010" in r.text
    assert "9810000011" not in r.text


# ---------------------------------------------------------------- actions
def test_approve_changes_status_and_writes_audit(client):
    """MANDATED: approve -> status change + audit row."""
    csrf = _auth(client)
    user, _ = _make_nurse_row("9812345678", status="PENDING")
    r = client.post(
        f"/admin/nurses/{user.id}/approve",
        data={"_csrf": csrf, "reason": "docs verified"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    assert NurseProfile.objects(user=user).first().verification_status == "APPROVED"
    audit = AdminAuditLog.objects(action="approve", module="nurses").first()
    assert audit is not None
    assert str(user.id) in (audit.target_id or "")
    assert "docs verified" in audit.summary


def test_nurse_profile_edit_updates_role_and_audit(client):
    csrf = _auth(client)
    user, profile = _make_nurse_row("9812345001", name="Nurse Before", status="APPROVED")
    page = client.get(f"/admin/nurses/{user.id}")
    assert page.status_code == 200 and "Profile details" in page.text
    response = client.post(
        f"/admin/nurses/{user.id}/update",
        data={"_csrf": csrf, "name": "Nurse After", "phone": "9812345002",
              "care_role": "CARETAKER", "father_name": "Ramesh Sharma",
              "new_password": "ResetByAdmin@1",
              "gender": "FEMALE", "permanent_address": "Permanent address",
              "alternative_address": "Current address"},
        follow_redirects=False,
    )
    assert response.status_code == 302, response.text
    user.reload(); profile.reload()
    assert user.name == "Nurse After" and user.phone == "9812345002"
    assert user.father_name == "Ramesh Sharma"
    assert verify_password("ResetByAdmin@1", user.password_hash)
    assert user.token_version == 1
    password_login = client.post(
        "/auth/login-password",
        json={"phone": "9812345002", "password": "ResetByAdmin@1"},
    )
    assert password_login.status_code == 200, password_login.text
    assert profile.nurse_type == "CARETAKER"
    assert profile.gender == "FEMALE"
    assert profile.permanent_address == "Permanent address"
    assert profile.alternative_address == "Current address"
    assert AdminAuditLog.objects(action="update", module="nurses", target_id=str(user.id)).count() == 1


def test_admin_can_add_edit_and_remove_nurse_documents(client):
    csrf = _auth(client)
    user, profile = _make_nurse_row("9812345003", name="Documents Nurse", status="APPROVED")
    response = client.post(
        f"/admin/nurses/{user.id}/documents",
        data={
            "_csrf": csrf,
            "profile_photo": "https://files.example/profile.jpg",
            "aadhaar_front": "private:nurse_documents/front.pdf",
            "aadhaar_back": "",
            "digital_signature": "",
            "qualification_docs": "https://files.example/degree.pdf\nprivate:nurse_documents/extra.pdf",
            "experience_docs": "",
            "medical_docs": "",
            "police_docs": "",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302, response.text
    profile.reload()
    assert profile.profile_photo == "https://files.example/profile.jpg"
    assert profile.aadhaar_front == "private:nurse_documents/front.pdf"
    assert profile.qualification_docs == [
        "https://files.example/degree.pdf", "private:nurse_documents/extra.pdf",
    ]
    assert AdminAuditLog.objects(action="update_documents", module="nurses").count() == 1

    cleared = client.post(
        f"/admin/nurses/{user.id}/documents",
        data={
            "_csrf": csrf, "profile_photo": "", "aadhaar_front": "",
            "aadhaar_back": "", "digital_signature": "", "qualification_docs": "",
            "experience_docs": "", "medical_docs": "", "police_docs": "",
        },
        follow_redirects=False,
    )
    assert cleared.status_code == 302
    profile.reload()
    assert not profile.profile_photo and profile.qualification_docs == []


def test_reject_requires_reason(client):
    csrf = _auth(client)
    user, _ = _make_nurse_row("9812345679", status="PENDING")
    # bina reason -> 400
    r = client.post(
        f"/admin/nurses/{user.id}/reject",
        data={"_csrf": csrf, "reason": ""}, follow_redirects=False,
    )
    assert r.status_code == 400
    assert NurseProfile.objects(user=user).first().verification_status == "PENDING"
    # reason ke saath -> REJECTED + audit
    r2 = client.post(
        f"/admin/nurses/{user.id}/reject",
        data={"_csrf": csrf, "reason": "fake docs"}, follow_redirects=False,
    )
    assert r2.status_code == 302
    assert NurseProfile.objects(user=user).first().verification_status == "REJECTED"
    assert AdminAuditLog.objects(action="reject").count() == 1


def test_block_bumps_token_version_app_token_dies(client, api_login):
    """MANDATED: block -> token_version bump -> app ka Bearer 401."""
    csrf = _auth(client)
    nurse, _ = _make_nurse_row("9813333333", status="APPROVED")
    # app login kaam karta hai (Bearer)
    h = api_login("9813333333", "Nurse@1234")
    assert client.get("/auth/me", headers=h).status_code == 200

    r = client.post(
        f"/admin/nurses/{nurse.id}/block", data={"_csrf": csrf},
        follow_redirects=False,
    )
    assert r.status_code == 302
    nurse.reload()
    assert nurse.is_active is False
    assert int(nurse.token_version) == 1
    # purana app token ab mar chuka
    assert client.get("/auth/me", headers=h).status_code == 401
    assert AdminAuditLog.objects(action="block").count() == 1

    # unblock -> active wapas (token tab bhi dead — re-login chahiye)
    r2 = client.post(
        f"/admin/nurses/{nurse.id}/unblock", data={"_csrf": csrf},
        follow_redirects=False,
    )
    assert r2.status_code == 302
    nurse.reload()
    assert nurse.is_active is True
    assert client.get("/auth/me", headers=h).status_code == 401


def test_face_reset_deletes_template(client):
    csrf = _auth(client)
    nurse, _ = _make_nurse_row("9814444444", status="APPROVED")
    NurseFaceTemplate(nurse=nurse, embeddings=[[0.1] * 8], engine="mock").save()

    r = client.post(
        f"/admin/nurses/{nurse.id}/face-reset", data={"_csrf": csrf},
        follow_redirects=False,
    )
    assert r.status_code == 302
    assert NurseFaceTemplate.objects(nurse=nurse).count() == 0
    assert AdminAuditLog.objects(action="face_reset").count() == 1

    # dobara -> 404 (koi template hi nahi)
    r2 = client.post(
        f"/admin/nurses/{nurse.id}/face-reset", data={"_csrf": csrf},
        follow_redirects=False,
    )
    assert r2.status_code == 404


def test_assign_duty_converts_rupees_to_paise(client, make_patient):
    csrf = _auth(client)
    nurse, _ = _make_nurse_row("9815555555", status="APPROVED")
    _, patient = make_patient()
    r = client.post(
        f"/admin/nurses/{nurse.id}/duty",
        data={
            "_csrf": csrf, "patient_id": str(patient.id),
            "shift": "NIGHT", "care_role": "NURSING",
            "price_rupees": "400", "ward": "W2", "room_no": "12",
            "duration_days": "14",
        },
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    duty = NurseDuty.objects(nurse=nurse).first()
    assert duty is not None
    assert duty.price_perday == 40000          # ₹400 -> 40000 PAISE
    assert duty.shift == "NIGHT"
    assert duty.is_active is True
    assert AdminAuditLog.objects(action="assign_duty").count() == 1

    # price <= 0 -> 400
    r2 = client.post(
        f"/admin/nurses/{nurse.id}/duty",
        data={
            "_csrf": csrf, "patient_id": str(patient.id),
            "shift": "DAY", "care_role": "NURSING", "price_rupees": "0",
        },
        follow_redirects=False,
    )
    assert r2.status_code == 400


# ---------------------------------------------------------------- detail + docs
def test_detail_masks_aadhaar(client):
    _auth(client)
    user, profile = _make_nurse_row("9816666666", status="APPROVED")
    profile.aadhaar_number = "123456789012"
    profile.save()
    r = client.get(f"/admin/nurses/{user.id}")
    assert r.status_code == 200
    assert "XXXX9012" in r.text
    assert "123456789012" not in r.text  # full aadhaar kabhi render nahi


def test_document_proxy_admin_only(client):
    _auth(client)
    user, profile = _make_nurse_row("9817777777", status="APPROVED")
    from pathlib import Path

    uploads = Path(__file__).resolve().parents[1] / "app" / "uploads" / "kyc"
    uploads.mkdir(parents=True, exist_ok=True)
    (uploads / "test_aadhaar.jpg").write_bytes(b"\xff\xd8\xff\xe0fakejpg")
    profile.aadhaar_front = "kyc/test_aadhaar.jpg"
    profile.save()

    r = client.get(
        f"/admin/nurses/{user.id}/doc", params={"field": "aadhaar_front"}
    )
    assert r.status_code == 200
    assert r.content.startswith(b"\xff\xd8")  # image bytes

    # list field: sirf 1 item hai -> idx=5 par 404 (whitelist + bounds)
    profile.qualification_docs = ["kyc/test_aadhaar.jpg"]
    profile.save()
    r2 = client.get(
        f"/admin/nurses/{user.id}/doc",
        params={"field": "qualification_docs", "idx": 5},
    )
    assert r2.status_code == 404
    # unknown field -> 400
    r3 = client.get(
        f"/admin/nurses/{user.id}/doc", params={"field": "../etc/passwd"}
    )
    assert r3.status_code == 400


def test_document_proxy_requires_login(client):
    user, profile = _make_nurse_row("9818888888", status="APPROVED")
    profile.aadhaar_front = "kyc/x.jpg"
    profile.save()
    client.cookies.clear()
    r = client.get(
        f"/admin/nurses/{user.id}/doc", params={"field": "aadhaar_front"},
        follow_redirects=False,
    )
    assert r.status_code == 302
    assert r.headers["location"] == "/admin/login"


# ---------------------------------------------------------------- permissions
def test_restricted_admin_forbidden_module_403_page(client, make_user):
    """MANDATED: restricted admin billing-only -> /admin/nurses par 403 page."""
    make_user(
        Role.ADMIN, "9777777777", password="Restr@1234",
        name="Billing Only", admin_permissions=["billing"],
    )
    assert _panel_login(client, "9777777777", "Restr@1234").status_code == 302
    r = client.get(
        "/admin/nurses", headers={"Accept": "text/html"}, follow_redirects=False
    )
    assert r.status_code == 403
    assert "Access Denied" in r.text

    # billing module allowed
    r2 = client.get(
        "/admin/billing", headers={"Accept": "text/html"}, follow_redirects=False
    )
    # billing page abhi group (e) mein banega — 404 (module check pass!) allowed
    assert r2.status_code in (200, 404)
    if r2.status_code == 404:
        assert "Access Denied" not in r2.text


def test_nurses_module_allowed_for_restricted_admin(client, make_user):
    make_user(
        Role.ADMIN, "9666666666", password="Nurse@Perm",
        name="Nurse Admin", admin_permissions=["nurses"],
    )
    assert _panel_login(client, "9666666666", "Nurse@Perm").status_code == 302
    r = client.get("/admin/nurses")
    assert r.status_code == 200
    # sidebar sirf allowed
    sidebar = r.text.split("<aside", 1)[1].split("</aside>", 1)[0]
    assert "Nurses" in sidebar
    assert "Billing" not in sidebar


# ---------------------------------------------------------------- create staff
def test_create_nurse_from_panel(client):
    """MANDATED: admin panel se nurse add — User+NurseProfile bante hain,
    list mein dikhta hai, audit row likhi jaati hai."""
    csrf = _auth(client)
    missing_password = client.post(
        "/admin/nurses/create",
        data={"_csrf": csrf, "name": "No Password", "phone": "9812345099",
              "care_role": "NURSING"},
        follow_redirects=False,
    )
    assert missing_password.status_code == 400

    r = client.post(
        "/admin/nurses/create",
        data={"_csrf": csrf, "name": "Panel Nurse", "phone": "9812345001",
              "password": "Nurse@1234", "care_role": "NURSING",
              "father_name": "Mohan Kumar", "gender": "MALE",
              "permanent_address": "Permanent address",
              "alternative_address": "Alternative address"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    u = User.objects(phone="9812345001").first()
    assert u is not None and u.role == Role.NURSE and u.is_active
    assert verify_password("Nurse@1234", u.password_hash)
    p = NurseProfile.objects(user=u).first()
    assert p is not None
    assert p.verification_status == "APPROVED"      # admin-created = trusted
    assert p.nurse_type == "NURSING"
    assert u.father_name == "Mohan Kumar"
    assert p.gender == "MALE"
    assert p.permanent_address == "Permanent address"
    assert p.alternative_address == "Alternative address"
    audit = AdminAuditLog.objects(action="create", module="nurses").first()
    assert audit is not None and str(u.id) in (audit.target_id or "")
    page = client.get("/admin/nurses", params={"q": "9812345001"})
    assert "9812345001" in page.text

    # duplicate phone -> 409
    r2 = client.post(
        "/admin/nurses/create",
        data={"_csrf": csrf, "name": "Dup", "phone": "9812345001",
              "password": "Nurse@1234", "care_role": "NURSING"},
        follow_redirects=False,
    )
    assert r2.status_code == 409, r2.text
    assert User.objects(phone="9812345001").count() == 1

    # bad phone -> 400
    r3 = client.post(
        "/admin/nurses/create",
        data={"_csrf": csrf, "name": "Bad", "phone": "12345",
              "care_role": "NURSING"},
        follow_redirects=False,
    )
    assert r3.status_code == 400, r3.text


def test_create_caretaker_appears_in_caretaker_list(client):
    """Caretaker add (bina duty) -> caretaker list mein nurse_type se aata hai."""
    csrf = _auth(client)
    r = client.post(
        "/admin/caretaker/create",
        data={"_csrf": csrf, "name": "Care Taker", "phone": "9812345002",
              "password": "CareTaker@1", "care_role": "CARETAKER"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    u = User.objects(phone="9812345002").first()
    assert u is not None and u.role == Role.NURSE
    p = NurseProfile.objects(user=u).first()
    assert p.nurse_type == "CARETAKER"
    assert p.verification_status == "APPROVED"
    assert verify_password("CareTaker@1", u.password_hash)

    page = client.get("/admin/caretaker", params={"q": "9812345002"})
    assert "9812345002" in page.text
    audit = AdminAuditLog.objects(action="create", module="caretaker").first()
    assert audit is not None

    # caretaker module ke bahar care_role -> 400
    r2 = client.post(
        "/admin/caretaker/create",
        data={"_csrf": csrf, "name": "X", "phone": "9812345003",
              "care_role": "NURSING"},
        follow_redirects=False,
    )
    assert r2.status_code == 400, r2.text


def test_create_staff_requires_module_permission(client, make_user):
    """Restricted admin (billing only) -> nurse create 403."""
    make_user(
        Role.ADMIN, "9777777776", password="Restr@1234",
        name="Billing Only 2", admin_permissions=["billing"],
    )
    assert _panel_login(client, "9777777776", "Restr@1234").status_code == 302
    page = client.get("/admin/login")  # just to have a csrf source if needed
    r = client.post(
        "/admin/nurses/create",
        data={"_csrf": _csrf_from(page.text), "name": "Nope",
              "phone": "9812345004", "care_role": "NURSING"},
        follow_redirects=False,
    )
    assert r.status_code == 403
    assert User.objects(phone="9812345004").count() == 0
