"""Phase 4 — payments: create-order (server-side amount), verify-signature
(HMAC), webhook (raw-body signature + idempotent), status, settings/public,
consent PDF. Sab kuch offline (mock_razorpay fixture)."""
import base64
import hashlib
import hmac
import io
import json
from datetime import datetime, timezone

from app.models.money import AllPaymentsHistory, UserJoiningFees
from app.models.settings import SiteSettings

SECRET = "test_secret_123456"  # conftest env RAZORPAY_KEY_SECRET


def _webhook_sig(payload: bytes) -> str:
    return hmac.new(SECRET.encode(), payload, hashlib.sha256).hexdigest()


def _payment_sig(order_id: str, payment_id: str) -> str:
    msg = f"{order_id}|{payment_id}".encode()
    return hmac.new(SECRET.encode(), msg, hashlib.sha256).hexdigest()


def _captured_payload(order_id: str, payment_id: str) -> dict:
    return {
        "event": "payment.captured",
        "payload": {"payment": {"entity": {"id": payment_id, "order_id": order_id}}},
    }


# ---------------------------------------------------------------- settings
def test_settings_public_no_auth(client):
    r = client.get("/settings/public")  # bina token ke
    assert r.status_code == 200
    body = r.json()
    assert body["require_onboarding_payment"] is False  # default flag OFF
    assert body["joining_fee_amount"] == 5000           # conftest env (PAISE)
    assert "secret" not in json.dumps(body).lower()


# ---------------------------------------------------------------- create-order
def test_create_order_amount_is_server_side(client, api_login, make_nurse, mock_razorpay):
    """Client ka amount field IGNORE — amount hamesha SiteSettings se."""
    make_nurse()
    h = api_login("9999999999", "Nurse@1234")
    r = client.post("/payments/create-order", json={"amount": 1}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["amount"] == 5000                    # ₹50 server-side (PAISE)
    assert body["order_id"].startswith("order_test_")
    assert body["currency"] == "INR"
    hist = AllPaymentsHistory.objects(purpose="JOINING").first()
    assert hist is not None and hist.status == "CREATED"
    assert hist.razorpay_payment_id.startswith("PENDING-")


def test_create_order_fee_not_configured(client, api_login, make_nurse, mock_razorpay):
    make_nurse()
    h = api_login("9999999999", "Nurse@1234")
    site = SiteSettings.objects().first() or SiteSettings()
    site.joining_fee_amount = 0
    site.save()
    r = client.post("/payments/create-order", headers=h)
    assert r.status_code == 400


def test_create_order_already_paid_409(client, api_login, make_nurse, mock_razorpay):
    nurse, _ = make_nurse()
    h = api_login("9999999999", "Nurse@1234")
    UserJoiningFees(
        user=nurse, amount=5000, status="PAID",
        order_id="order_old", payment_id="pay_old",
    ).save()
    r = client.post("/payments/create-order", headers=h)
    assert r.status_code == 409


# ---------------------------------------------------------------- verify-signature
def test_verify_signature_valid_and_idempotent(client, api_login, make_nurse, mock_razorpay):
    make_nurse()
    h = api_login("9999999999", "Nurse@1234")
    order_id = client.post("/payments/create-order", json={}, headers=h).json()["order_id"]

    sig = _payment_sig(order_id, "pay_123")
    r = client.post(
        "/payments/verify-signature",
        json={"order_id": order_id, "payment_id": "pay_123", "signature": sig},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "PAID"
    assert r.json()["idempotent"] is False

    # DOBARA verify = idempotent no-op (double-credit NAHI)
    r2 = client.post(
        "/payments/verify-signature",
        json={"order_id": order_id, "payment_id": "pay_123", "signature": sig},
        headers=h,
    )
    assert r2.status_code == 200
    assert r2.json()["idempotent"] is True
    assert AllPaymentsHistory.objects().count() == 1
    assert UserJoiningFees.objects(status="PAID").count() == 1


def test_verify_signature_invalid_400(client, api_login, make_nurse, mock_razorpay):
    make_nurse()
    h = api_login("9999999999", "Nurse@1234")
    order_id = client.post("/payments/create-order", json={}, headers=h).json()["order_id"]
    r = client.post(
        "/payments/verify-signature",
        json={"order_id": order_id, "payment_id": "pay_bad", "signature": "deadbeef" * 8},
        headers=h,
    )
    assert r.status_code == 400
    assert AllPaymentsHistory.objects(status="PAID").count() == 0  # kabhi PAID nahi


# ---------------------------------------------------------------- webhook
def test_webhook_invalid_signature_400(client, api_login, make_nurse, mock_razorpay):
    make_nurse()
    h = api_login("9999999999", "Nurse@1234")
    order_id = client.post("/payments/create-order", json={}, headers=h).json()["order_id"]
    payload = json.dumps(_captured_payload(order_id, "pay_wh")).encode()
    r = client.post(
        "/payments/webhook",
        content=payload,
        headers={"X-Razorpay-Signature": "bogus", "Content-Type": "application/json"},
    )
    assert r.status_code == 400
    assert AllPaymentsHistory.objects(status="PAID").count() == 0


def test_webhook_payment_captured_idempotent(client, api_login, make_nurse, mock_razorpay):
    make_nurse()
    h = api_login("9999999999", "Nurse@1234")
    order_id = client.post("/payments/create-order", json={}, headers=h).json()["order_id"]
    payload = json.dumps(_captured_payload(order_id, "pay_wh1")).encode()
    headers = {"X-Razorpay-Signature": _webhook_sig(payload), "Content-Type": "application/json"}

    r = client.post("/payments/webhook", content=payload, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "PAID"
    assert r.json()["idempotent"] is False

    # SAME event dobara -> no double-record
    r2 = client.post("/payments/webhook", content=payload, headers=headers)
    assert r2.status_code == 200
    assert r2.json()["idempotent"] is True
    assert AllPaymentsHistory.objects().count() == 1
    assert AllPaymentsHistory.objects(status="PAID").count() == 1


def test_webhook_payment_failed(client, api_login, make_nurse, mock_razorpay):
    make_nurse()
    h = api_login("9999999999", "Nurse@1234")
    order_id = client.post("/payments/create-order", json={}, headers=h).json()["order_id"]
    payload = json.dumps(
        {"event": "payment.failed",
         "payload": {"payment": {"entity": {"id": "pay_fail", "order_id": order_id}}}}
    ).encode()
    r = client.post(
        "/payments/webhook",
        content=payload,
        headers={"X-Razorpay-Signature": _webhook_sig(payload), "Content-Type": "application/json"},
    )
    assert r.status_code == 200
    assert AllPaymentsHistory.objects(status="FAILED").count() == 1
    assert AllPaymentsHistory.objects(status="PAID").count() == 0


# ---------------------------------------------------------------- status / my-status
def test_order_status_owner_or_admin(client, api_login, make_nurse, make_staff, mock_razorpay):
    make_nurse()
    make_staff()                                    # dusra user (non-owner)
    h = api_login("9999999999", "Nurse@1234")
    order_id = client.post("/payments/create-order", json={}, headers=h).json()["order_id"]

    assert client.get(f"/payments/status/{order_id}", headers=h).status_code == 200

    other = api_login("6555555555", "Staff@123")   # staff = dusra user
    assert client.get(f"/payments/status/{order_id}", headers=other).status_code == 403

    admin = api_login("9000000001", "Admin@12345")
    assert client.get(f"/payments/status/{order_id}", headers=admin).status_code == 200


def test_create_order_patient_amount_from_bill(
    client, api_login, make_patient, mock_razorpay
):
    """Patient order: amount = apne bill ka total (server-side), doosre ki
    bill par 404, PAID bill par 409."""
    _, patient = make_patient()
    p2u, p2 = make_patient(phone="8888888877", name="Patient Two")
    ha = api_login("9000000001", "Admin@12345")
    bill = client.post(
        "/billing/generate",
        json={"patient_id": str(patient.id),
              "period_from": "2026-01-01", "period_to": "2026-01-31",
              "items": [{"description": "Room", "qty": 1, "rate": 77000}]},
        headers=ha,
    ).json()["bill"]
    bill2 = client.post(
        "/billing/generate",
        json={"patient_id": str(p2.id),
              "period_from": "2026-01-01", "period_to": "2026-01-31",
              "items": [{"description": "Room", "qty": 1, "rate": 10000}]},
        headers=ha,
    ).json()["bill"]

    hp = api_login("8888888888", "Patient@123")

    # DRAFT par order nahi — pehle finalize (DRAFT -> UNPAID)
    client.post(f"/billing/{bill['id']}/finalize", headers=ha)

    # amount = bill.total (77000) — client koi amount bhejta hi nahi
    r = client.post(
        "/payments/create-order-patient", json={"bill_id": bill["id"]}, headers=hp
    )
    assert r.status_code == 200, r.text
    assert r.json()["amount"] == 77000

    # doosre patient ki bill -> 404 (own bill hi)
    assert client.post(
        "/payments/create-order-patient", json={"bill_id": bill2["id"]}, headers=hp
    ).status_code == 404

    # bill PAID -> dobara order 409
    client.post(f"/billing/{bill['id']}/mark-paid",
                json={"mode": "cash"}, headers=ha)
    assert client.post(
        "/payments/create-order-patient", json={"bill_id": bill["id"]}, headers=hp
    ).status_code == 409

    # hist row purpose=BILL ban chuki hai
    from app.models.money import AllPaymentsHistory

    assert AllPaymentsHistory.objects(purpose="BILL").count() >= 1


def test_my_status_paid_flow(client, api_login, make_nurse, mock_razorpay):
    make_nurse()
    h = api_login("9999999999", "Nurse@1234")
    r = client.get("/payments/my-status", headers=h)
    assert r.status_code == 200
    assert r.json()["paid"] is False
    assert r.json()["require_onboarding_payment"] is False

    order_id = client.post("/payments/create-order", json={}, headers=h).json()["order_id"]
    client.post(
        "/payments/verify-signature",
        json={"order_id": order_id, "payment_id": "pay_ms", "signature": _payment_sig(order_id, "pay_ms")},
        headers=h,
    )
    r2 = client.get("/payments/my-status", headers=h)
    assert r2.json()["paid"] is True


# ---------------------------------------------------------------- consent PDF
def _data_url_png() -> str:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (12, 12), (200, 30, 30)).save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    return f"data:image/png;base64,{b64}"


def test_consign_pdf_created_and_downloadable(client, api_login, make_nurse):
    """Sign par PDF banti hai + sha256 stored; GET sirf apni (404/403 scoping)."""
    from pathlib import Path

    make_nurse()
    h = api_login("9999999999", "Nurse@1234")
    payload = {
        "shift_type": "DAY",
        "duty_hours": 8,
        "salary": 50000,
        "payment_mode": "UPI",
        "salary_date": "5th monthly",
        "accepted_terms": True,
        "accepted_duty": True,
        "accepted_payment": True,
        "signature": _data_url_png(),
    }
    r = client.post("/nurse/consent/sign", json=payload, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["pdf_path"].startswith("uploads/consents/")
    assert len(body["pdf_sha256"]) == 64

    # file actually exists + hash matches bytes
    app_root = Path(__file__).resolve().parents[1] / "app"
    pdf_file = app_root / body["pdf_path"]
    assert pdf_file.exists()
    assert hashlib.sha256(pdf_file.read_bytes()).hexdigest() == body["pdf_sha256"]

    # download (apni consent)
    r2 = client.get("/nurse/consent/pdf", headers=h)
    assert r2.status_code == 200
    assert r2.headers["content-type"] == "application/pdf"
    assert r2.content.startswith(b"%PDF")

    # doosri nurse (bina consent) -> 404
    make_nurse(phone="9999999988", name="Nurse 2")
    h2 = api_login("9999999988", "Nurse@1234")
    assert client.get("/nurse/consent/pdf", headers=h2).status_code == 404

    # patient role -> 403 (sirf nurse apni consent)
    from app.core.security import hash_password
    from app.models.user import Role, User

    patient = User(
        role=Role.PATIENT, phone="7777777766",
        password_hash=hash_password("Pat@12345"),
    ).save()
    assert patient is not None
    login = client.post(
        "/auth/login-password",
        json={"phone": "7777777766", "password": "Pat@12345"},
    )
    assert login.status_code == 200
    hp = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/nurse/consent/pdf", headers=hp).status_code == 403
