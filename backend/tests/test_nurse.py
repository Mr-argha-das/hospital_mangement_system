"""Nurse routes: self-signup, masking, consent, duty gates, visits,
patient scoping, location, salary, role guards, old-token rejection."""
from datetime import datetime
from io import BytesIO
from pathlib import Path

from PIL import Image

from app.core.config import settings
from app.core.security import create_access_token
from app.models.nurse import (
    BankDetails,
    NurseAttendance,
    NurseConsent,
    NurseLiveLocation,
    NurseProfile,
    NurseSalary,
)
from app.models.settings import get_site_settings
from app.models.user import Role, User


def api_login_for(client, phone: str, password: str) -> dict[str, str]:
    r = client.post("/auth/login-password", json={"phone": phone, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ---------------------------------------------------------------- self-signup
def test_self_signup_creates_user_and_profile(client):
    r = client.post(
        "/nurse/self-signup",
        json={
            "phone": "+91 60000-11111",   # normalize -> 6000011111
            "name": "Nurse Asha",
            "father_name": "Ramesh Sharma",
            "password": "Nurse@1234",
            "nurse_type": "GNM",
            "gender": "FEMALE",
            "permanent_address": "Permanent address, Jaipur",
            "alternative_address": "Current address, Ajmer",
            "aadhaar_front": "https://cdn/aad_front.jpg",
            "aadhaar_back": "https://cdn/aad_back.jpg",
            "aadhaar_number": "123456789012",
            "qualification_docs": ["https://cdn/degree.pdf"],
            "profile_photo": "https://cdn/photo.jpg",
            "bank": {
                "account_holder_name": "Asha",
                "bank_name": "SBI",
                "account_number": "123456789012",
                "ifsc_code": "SBIN0001234",
            },
        },
    )
    assert r.status_code == 201, r.text

    user = User.objects(phone="6000011111").first()
    assert user is not None
    assert user.role == Role.NURSE
    assert user.father_name == "Ramesh Sharma"
    assert user.password_hash and "Nurse@1234" not in user.password_hash  # hashed

    # The password supplied during registration must work immediately in the app.
    login = client.post(
        "/auth/login-password",
        json={"phone": "6000011111", "password": "Nurse@1234"},
    )
    assert login.status_code == 200, login.text
    assert login.json()["user"]["role"] == Role.NURSE

    profile = NurseProfile.objects(user=user).first()
    assert profile is not None
    assert profile.verification_status == "PENDING"   # admin approve karega
    assert profile.gender == "FEMALE"
    assert profile.permanent_address == "Permanent address, Jaipur"
    assert profile.alternative_address == "Current address, Ajmer"
    assert profile.aadhaar_number == "123456789012"   # DB mein full
    assert profile.bank.bank_name == "SBI"
    assert profile.created_by == "ADMIN"


def test_self_signup_duplicate_phone_409(client, make_nurse):
    make_nurse(phone="6000011111")
    r = client.post(
        "/nurse/self-signup",
        json={"phone": "+91 60000-11111", "name": "Dup", "password": "Nurse@1234"},
    )
    assert r.status_code == 409
    assert r.json()["detail"] == "Phone already registered"


def test_self_signup_invalid_phone_422(client):
    r = client.post("/nurse/self-signup", json={"phone": "12345"})
    assert r.status_code == 422


def test_self_signup_requires_password(client):
    """Password login is the app sign-in; passwordless nurse signup is rejected."""
    r = client.post(
        "/nurse/self-signup", json={"phone": "9999999999", "name": "Nurse Otp"}
    )
    assert r.status_code == 422
    assert User.objects(phone="9999999999").first() is None


# ---------------------------------------------------------------- masking
def test_self_signup_me_masks_aadhaar_and_bank(client, make_nurse):
    user, profile = make_nurse(phone="9999999999", aadhaar_number="123456789012")
    user.father_name = "Ramesh Sharma"
    user.save()
    profile.gender = "FEMALE"
    profile.permanent_address = "Permanent address, Jaipur"
    profile.alternative_address = "Current address, Ajmer"
    profile.bank = BankDetails(
        account_holder_name="Rani",
        bank_name="HDFC",
        account_number="998877665544",
        ifsc_code="HDFC0001234",
    )
    profile.save()

    headers = api_login_for(client, "9999999999", "Nurse@1234")
    r = client.get("/nurse/self-signup/me", headers=headers)
    assert r.status_code == 200
    body = r.json()
    # aadhaar: sirf last 4 ("123456789012" -> last4 "9012")
    assert body["aadhaar_number"] == "XXXX9012"
    assert body["father_name"] == "Ramesh Sharma"
    assert body["gender"] == "FEMALE"
    assert body["permanent_address"] == "Permanent address, Jaipur"
    assert body["alternative_address"] == "Current address, Ajmer"
    # bank: account number masked
    assert body["bank"]["account_number"] == "XXXX5544"
    # kabhi full values leak nahi
    assert "123456789012" not in r.text
    assert "998877665544" not in r.text
    assert "password_hash" not in r.text


def test_self_signup_update_ignores_admin_fields(client, make_nurse):
    user, profile = make_nurse(
        phone="9999999999", verification="PENDING", signature_verified=False
    )
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    r = client.put(
        "/nurse/self-signup/update",
        headers=headers,
        json={
            "name": "Updated Name",
            "gender": "MALE",
            "permanent_address": "New permanent address",
            "alternative_address": "New alternate address",
            "verification_status": "APPROVED",       # ignore
            "digital_signature_verify": True,        # ignore
            "aadhaar_verified": True,                # ignore
        },
    )
    assert r.status_code == 200, r.text
    profile.reload()
    user.reload()
    assert user.name == "Updated Name"
    assert profile.gender == "MALE"
    assert profile.permanent_address == "New permanent address"
    assert profile.alternative_address == "New alternate address"
    assert profile.verification_status == "PENDING"
    assert profile.digital_signature_verify is False
    assert profile.aadhaar_verified is False


# ---------------------------------------------------------------- consent
def _consent_payload(**overrides):
    payload = {
        "shift_type": "DAY",
        "duty_hours": 10,
        "salary": 15000,
        "payment_mode": "BANK",
        "salary_date": "5th of month",
        "accepted_terms": True,
        "accepted_duty": True,
        "accepted_payment": True,
        "signature": "data:image/png;base64,AAAA",
    }
    payload.update(overrides)
    return payload


def test_consent_sign_and_status(client, make_nurse):
    make_nurse(phone="9999999999")
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    r = client.get("/nurse/consent/status", headers=headers)
    assert r.json()["signed"] is False

    r = client.post("/nurse/consent/sign", headers=headers, json=_consent_payload())
    assert r.status_code == 200, r.text

    r = client.get("/nurse/consent/status", headers=headers)
    body = r.json()
    assert body["exists"] is True
    assert body["signed"] is True
    assert body["admin_verified"] is False

    # Terms shown before signing are snapshotted into the consent record/PDF.
    user = User.objects(phone="9999999999").first()
    consent = NurseConsent.objects(nurse=user).first()
    assert "Nurse Consent" in consent.terms_html
    assert NurseProfile.objects(user=user).first().digital_signature == "data:image/png;base64,AAAA"


def test_consent_sign_blocked_when_admin_has_not_published_terms(client, make_nurse):
    make_nurse(phone="9999999999")
    site = get_site_settings()
    site.nurse_consent_terms_html = ""
    site.save()
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    response = client.post(
        "/nurse/consent/sign", headers=headers, json=_consent_payload()
    )
    assert response.status_code == 409
    assert "terms are not published" in response.json()["detail"].lower()


def test_consent_requires_all_three_flags(client, make_nurse):
    make_nurse(phone="9999999999")
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    r = client.post(
        "/nurse/consent/sign",
        headers=headers,
        json=_consent_payload(accepted_payment=False),
    )
    assert r.status_code == 422


def test_consent_resign_blocked_after_admin_verified(client, make_nurse):
    user, _ = make_nurse(phone="9999999999")
    NurseConsent(nurse=user, admin_verified=True, signed_at=datetime(2026, 1, 1)).save()
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    r = client.post("/nurse/consent/sign", headers=headers, json=_consent_payload())
    assert r.status_code == 409


# ---------------------------------------------------------------- duty gates
def test_check_in_blocked_for_unapproved_nurse(client, make_nurse, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999", verification="PENDING")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    r = client.post("/nurse/duty/check-in", headers=headers)
    assert r.status_code == 403
    assert "not approved" in r.json()["detail"].lower()


def test_check_in_blocked_without_verified_signature(client, make_nurse, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999", signature_verified=False)
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    r = client.post("/nurse/duty/check-in", headers=headers)
    assert r.status_code == 403
    assert "signature" in r.json()["detail"].lower()


def test_check_in_requires_active_duty(client, make_nurse):
    make_nurse(phone="9999999999")  # approved + signature, par koi duty nahi
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    r = client.post("/nurse/duty/check-in", headers=headers)
    assert r.status_code == 400
    assert "no active duty" in r.json()["detail"].lower()


def test_double_check_in_blocked(client, make_nurse, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    r1 = client.post("/nurse/duty/check-in", headers=headers)
    assert r1.status_code == 200
    r2 = client.post("/nurse/duty/check-in", headers=headers)
    assert r2.status_code == 409

    # status endpoint reflect karta hai
    r = client.get("/nurse/duty/status", headers=headers)
    body = r.json()
    assert body["has_active_duty"] is True
    assert body["checked_in"] is True


def test_check_out_without_check_in_blocked(client, make_nurse, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    r = client.post("/nurse/duty/check-out", headers=headers)
    assert r.status_code == 400
    assert "check-in required" in r.json()["detail"].lower()


def test_check_in_out_flow_and_double_checkout(client, make_nurse, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    duty = make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    assert client.post("/nurse/duty/check-in", headers=headers).status_code == 200
    assert client.post("/nurse/duty/check-out", headers=headers).status_code == 200
    assert client.post("/nurse/duty/check-out", headers=headers).status_code == 409

    duty.reload()
    assert duty.check_in is not None and duty.check_out is not None
    attendance = NurseAttendance.objects(nurse=nurse_user).first()
    assert attendance is not None
    assert attendance.punch_in_at is not None and attendance.punch_out_at is not None

    r = client.get("/nurse/duty/current", headers=headers)
    assert r.json()["duty"]["check_in"] is not None


# ---------------------------------------------------------------- visits
def test_visit_requires_assigned_patient(client, make_nurse, make_patient):
    make_nurse(phone="9999999999")
    _, unassigned = make_patient(phone="8888888888")
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    r = client.post(
        "/nurse/visit", headers=headers, json={"patient_id": str(unassigned.id)}
    )
    assert r.status_code == 404


def test_visit_flow_and_single_active_visit(client, make_nurse, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    r = client.post(
        "/nurse/visit",
        headers=headers,
        json={"patient_id": str(pprofile.id), "note": "Morning round"},
    )
    assert r.status_code == 201, r.text
    visit_id = r.json()["visit"]["id"]

    # ek time par ek ACTIVE visit
    r = client.post("/nurse/visit", headers=headers, json={"patient_id": str(pprofile.id)})
    assert r.status_code == 409

    r = client.get("/nurse/visits", headers=headers)
    assert len(r.json()["visits"]) == 1

    r = client.post(f"/nurse/visits/{visit_id}/complete", headers=headers)
    assert r.status_code == 200
    # dobara complete -> 409
    r = client.post(f"/nurse/visits/{visit_id}/complete", headers=headers)
    assert r.status_code == 409
    # ab nayi visit chal sakti hai
    r = client.post("/nurse/visit", headers=headers, json={"patient_id": str(pprofile.id)})
    assert r.status_code == 201


def test_visit_complete_only_own_visit(client, make_nurse, make_patient, make_duty, make_user):
    nurse_a, _ = make_nurse(phone="9999999999")
    nurse_b = make_user(Role.NURSE, "6000011111", password="Nurse@1234", name="Nurse B")
    NurseProfile(user=nurse_b, verification_status="APPROVED", digital_signature_verify=True).save()
    _, pprofile = make_patient()
    make_duty(nurse_a, pprofile)

    headers_a = api_login_for(client, "9999999999", "Nurse@1234")
    r = client.post(
        "/nurse/visit", headers=headers_a, json={"patient_id": str(pprofile.id)}
    )
    visit_id = r.json()["visit"]["id"]

    headers_b = api_login_for(client, "6000011111", "Nurse@1234")
    r = client.post(f"/nurse/visits/{visit_id}/complete", headers=headers_b)
    assert r.status_code == 404


# ---------------------------------------------------------------- patients scoping
def test_patients_list_only_assigned(client, make_nurse, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, assigned = make_patient(phone="8888888888", name="Assigned Kumar")
    _, unassigned = make_patient(phone="8888888877", name="Stranger Singh")
    make_duty(nurse_user, assigned)

    headers = api_login_for(client, "9999999999", "Nurse@1234")
    r = client.get("/nurse/patients", headers=headers)
    assert r.status_code == 200
    patients = r.json()["patients"]
    assert len(patients) == 1
    assert patients[0]["patient_id"] == str(assigned.id)


def test_unassigned_patient_detail_404(client, make_nurse, make_patient):
    make_nurse(phone="9999999999")
    _, stranger = make_patient(phone="8888888877")
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    r = client.get(f"/nurse/patients/{stranger.id}", headers=headers)
    assert r.status_code == 404


def test_assigned_patient_detail_ok_no_secrets(client, make_nurse, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, assigned = make_patient(phone="8888888888", diagnosis="Post-stroke care")
    make_duty(nurse_user, assigned)
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    r = client.get(f"/nurse/patients/{assigned.id}", headers=headers)
    assert r.status_code == 200
    assert r.json()["patient"]["diagnosis"] == "Post-stroke care"
    assert "password" not in r.text.lower()


def test_notes_vitals_medications_on_assigned_patient(client, make_nurse, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    base = f"/nurse/patients/{pprofile.id}"

    # notes
    r = client.post(f"{base}/notes", headers=headers, json={"content": "Patient ate well"})
    assert r.status_code == 201
    r = client.get(f"{base}/notes", headers=headers)
    assert len(r.json()["notes"]) == 1

    # vitals — valid
    r = client.post(
        f"{base}/vitals", headers=headers, json={"bp": "120/80", "pulse": 72}
    )
    assert r.status_code == 201
    r = client.get(f"{base}/vitals", headers=headers)
    assert len(r.json()["vitals"]) == 1

    # vitals — validation errors
    r = client.post(f"{base}/vitals", headers=headers, json={})  # koi measurement nahi
    assert r.status_code == 422
    r = client.post(f"{base}/vitals", headers=headers, json={"pulse": "high"})  # wrong type
    assert r.status_code == 422

    # medications
    r = client.post(
        f"{base}/medications",
        headers=headers,
        json={"medicine_name": "Paracetamol", "dosage": "500mg"},
    )
    assert r.status_code == 201
    r = client.get(f"{base}/medications", headers=headers)
    assert len(r.json()["medications"]) == 1


def test_notes_on_unassigned_patient_404(client, make_nurse, make_patient):
    make_nurse(phone="9999999999")
    _, stranger = make_patient(phone="8888888877")
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    r = client.post(
        f"/nurse/patients/{stranger.id}/notes",
        headers=headers,
        json={"content": "sneaky note"},
    )
    assert r.status_code == 404


# ---------------------------------------------------------------- location (Phase 3 rules)
def test_location_update_requires_checkin_throttles_and_stops(
    client, make_nurse, make_patient, make_duty
):
    """Phase 3 rules: sirf checked-in nurse ke ping, accuracy<=1000m,
    20s throttle, check-out ke baad band."""
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    body = {"latitude": 26.9124, "longitude": 75.7873, "accuracy": 12}

    # check-in se pehle ping nahi chalte
    r = client.post("/nurse/location/update", headers=headers, json=body)
    assert r.status_code == 403
    assert "check-in" in r.json()["detail"].lower()

    # manual check-in
    assert client.post("/nurse/duty/check-in", headers=headers).status_code == 200

    # pehli ping OK (upsert)
    r = client.post("/nurse/location/update", headers=headers, json=body)
    assert r.status_code == 200
    assert r.json()["ignored"] is False

    # turant doosri ping -> throttle (20s window), values na badlein
    r = client.post(
        "/nurse/location/update",
        headers=headers,
        json={"latitude": 26.92, "longitude": 75.79, "accuracy": 8},
    )
    assert r.status_code == 200
    assert r.json()["ignored"] is True

    user = User.objects(phone="9999999999").first()
    assert NurseLiveLocation.objects(nurse=user).count() == 1
    assert NurseLiveLocation.objects(nurse=user).first().lat == 26.9124

    # accuracy > 1000m -> ignore (store nahi)
    r = client.post(
        "/nurse/location/update",
        headers=headers,
        json={"latitude": 26.91, "longitude": 75.78, "accuracy": 1500},
    )
    assert r.status_code == 200
    assert r.json()["ignored"] is True

    # galat coordinate format -> 422
    r = client.post(
        "/nurse/location/update", headers=headers, json={"latitude": 999, "longitude": 0, "accuracy": 5}
    )
    assert r.status_code == 422

    # check-out ke baad ping band
    assert client.post("/nurse/duty/check-out", headers=headers).status_code == 200
    r = client.post("/nurse/location/update", headers=headers, json=body)
    assert r.status_code == 403


# ---------------------------------------------------------------- salary
def test_salary_my_and_advance_request(client, make_nurse):
    nurse_user, _ = make_nurse(phone="9999999999")
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    r = client.get("/nurse/salary/my", headers=headers)
    assert r.json()["salaries"] == []

    # bina salary record ke advance -> 404
    r = client.post("/nurse/salary/advance-request", headers=headers, json={"amount": 3000})
    assert r.status_code == 404

    from app.services.nurse_service import utcnow

    month = utcnow().strftime("%Y-%m")
    NurseSalary(nurse=nurse_user, month=month, base=15000).save()

    r = client.post("/nurse/salary/advance-request", headers=headers, json={"amount": 3000})
    assert r.status_code == 200, r.text
    assert r.json()["salary"]["advance"] == 3000

    # dobara advance -> 409
    r = client.post("/nurse/salary/advance-request", headers=headers, json={"amount": 1000})
    assert r.status_code == 409

    r = client.get("/nurse/salary/my", headers=headers)
    assert len(r.json()["salaries"]) == 1
    # response mein nurse internals/bank nahi
    assert "bank" not in r.text.lower()
    assert "password" not in r.text.lower()


# ---------------------------------------------------------------- guards
def test_patient_role_blocked_from_nurse_routes(client, make_patient):
    make_patient()  # phone 8888888888
    headers = api_login_for(client, "8888888888", "Patient@123")
    assert client.get("/nurse/patients", headers=headers).status_code == 403
    assert client.post("/nurse/duty/check-in", headers=headers).status_code == 403


def test_old_token_version_rejected_on_nurse_route(client, make_nurse):
    nurse_user, _ = make_nurse(phone="9999999999")
    token = create_access_token(nurse_user)  # tv=0 wala token
    nurse_user.bump_token_version()          # kill-switch trip
    nurse_user.save()

    r = client.get(
        "/nurse/patients", headers={"Authorization": f"Bearer {token}"}
    )
    assert r.status_code == 401
    assert r.json()["detail"] == "Token has been revoked"


def test_blocked_nurse_gets_401(client, make_nurse, api_login):
    make_nurse(phone="9999999999")
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    # admin block kare (super admin)
    from app.models.user import User as U

    nurse = U.objects(phone="9999999999").first()
    admin_headers = api_login_for(
        client, settings.DEFAULT_ADMIN_PHONE, settings.DEFAULT_ADMIN_PASSWORD
    )
    r = client.post(f"/auth/admin/users/{nurse.id}/block", headers=admin_headers)
    assert r.status_code == 200
    assert client.get("/nurse/patients", headers=headers).status_code == 401


def test_nurse_document_upload_requires_auth_and_stores_private_file(client, make_nurse):
    user, _profile = make_nurse(phone="9999912345", password="Nurse@1234")
    image = BytesIO()
    Image.new("RGB", (8, 8), (30, 80, 150)).save(image, format="PNG")
    payload = image.getvalue()

    rejected = client.post(
        "/nurse/documents/upload",
        files={"file": ("certificate.png", payload, "image/png")},
    )
    assert rejected.status_code == 401

    headers = api_login_for(client, user.phone, "Nurse@1234")
    uploaded = client.post(
        "/nurse/documents/upload",
        headers=headers,
        files={"file": ("certificate.png", payload, "image/png")},
    )
    assert uploaded.status_code == 200, uploaded.text
    reference = uploaded.json()["file_url"]
    assert reference.startswith("private:nurse_documents/")
    path = Path(__file__).resolve().parents[1] / "app" / "private_uploads" / reference.removeprefix("private:")
    try:
        assert path.is_file() and path.read_bytes() == payload
    finally:
        path.unlink(missing_ok=True)
