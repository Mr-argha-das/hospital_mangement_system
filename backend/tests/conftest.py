"""Pytest setup — order matters:

1. Sabse PEHLE env vars set (config import se pehle — warna Settings validation fail).
2. mongomock se DB connect (real MongoDB nahi chalta tests mein).
3. TestClient(app) lifespan chalata hai -> connect_db skip + default admin seed.
4. Har test se pehle SAARI collections clean + default admin dobara seed.
5. Role factories: make_user / make_nurse / make_patient / make_doctor /
   make_relative / make_staff / make_duty.
6. Phase 4: mock_razorpay + mock_fcm fixtures (network kabhi nahi).
"""
import os

# --- env vars BEFORE any app import (rule 1: secrets sirf env se) ---
os.environ["ENVIRONMENT"] = "test"
os.environ["MONGO_URI"] = "mongodb://localhost:27017/wecare_test"
os.environ["MONGO_DB_NAME"] = "wecare_test"
os.environ["JWT_SECRET"] = "pytest-only-secret-key-0123456789abcd"
os.environ["DEFAULT_ADMIN_PHONE"] = "9000000001"
os.environ["DEFAULT_ADMIN_NAME"] = "Super Admin"
os.environ["DEFAULT_ADMIN_PASSWORD"] = "Admin@12345"
os.environ["TEST_PHONE_NUMBERS"] = "9999999999,8888888888"
os.environ["TEST_OTP"] = "123456"
# Phase 3: face attendance tests MockFaceMatcher use karte hain (zero ML)
os.environ["FACE_ENGINE"] = "mock"
# Phase 4: payments (test keys — real keys kabhi repo mein nahi)
os.environ["RAZORPAY_KEY_ID"] = "rzp_test_dummykey"
os.environ["RAZORPAY_KEY_SECRET"] = "test_secret_123456"
os.environ["JOINING_FEE_AMOUNT_PAISE"] = "5000"
# Module visibility flags — tests mein TRUE taaki billing/payments pages
# (aur unke tests) covered rahein; flag-OFF behaviour naye feature-flag tests
# monkeypatch se verify karte hain.
os.environ["ADMIN_SHOW_BILLING"] = "true"
os.environ["ADMIN_SHOW_PAYMENTS"] = "true"

import mongomock
import pytest
from fastapi.testclient import TestClient
from mongoengine import connect, disconnect

from app.core.security import hash_password
from app.main import app, ensure_default_admin
from app.models.audit import AdminAuditLog
from app.models.import_batch import ImportBatch
from app.models.doctor import DoctorProfile, DoctorVisit
from app.models.money import (
    AllPaymentsHistory,
    BillCounter,
    PatientBill,
    StaffSalary,
    DoctorSalary,
    UserJoiningFees,
)
from app.models.nurse import (
    FacePunchLog,
    NurseAttendance,
    NurseConsent,
    NurseDuty,
    NurseFaceTemplate,
    NurseLiveLocation,
    NurseProfile,
    NurseSalary,
    NurseVisit,
)
from app.models.ops import Complaint, FCMToken, Medicine, Notification, SOSAlert
from app.models.patient import (
    PatientDailyNote,
    PatientMedication,
    PatientProfile,
    PatientVitals,
    RelativeAccess,
)
from app.models.settings import SiteSettings
from app.models.staff import StaffProfile
from app.models.user import HospitalModel, Role, User

# Har test se pehle in sabhi ko drop karna hai (state leak nahi)
ALL_DOCUMENTS = [
    User,
    HospitalModel,
    NurseProfile,
    NurseDuty,
    NurseVisit,
    NurseLiveLocation,
    NurseConsent,
    NurseSalary,
    NurseFaceTemplate,
    NurseAttendance,
    FacePunchLog,
    PatientProfile,
    PatientDailyNote,
    PatientVitals,
    PatientMedication,
    RelativeAccess,
    DoctorProfile,
    DoctorVisit,
    StaffProfile,
    Medicine,
    Complaint,
    # --- Phase 4 ---
    BillCounter,
    UserJoiningFees,
    AllPaymentsHistory,
    PatientBill,
    DoctorSalary,
    StaffSalary,
    SiteSettings,
    SOSAlert,
    Notification,
    FCMToken,
    # --- Phase 5 ---
    AdminAuditLog,
    # --- Data Import ---
    ImportBatch,
]


@pytest.fixture(scope="session")
def client():
    # mongomock — in-memory, koi real MongoDB nahi
    connect(
        "wecare_test",
        mongo_client_class=mongomock.MongoClient,
        uuidRepresentation="standard",
    )
    with TestClient(app) as c:
        # lifespan: connect_db() skip (pehle se connected) + default admin seed
        yield c
    disconnect()


@pytest.fixture(autouse=True)
def fresh_db(client):
    """Har test fresh DB par + default admin seeded."""
    for doc_cls in ALL_DOCUMENTS:
        doc_cls.drop_collection()
    ensure_default_admin()
    from app.services.panel_auth import reset_login_rate

    reset_login_rate()  # Phase 5: login rate-limit state test leak nahi
    client.cookies.clear()  # panel session cookies test-to-test leak nahi
    yield


# ---------------------------------------------------------------- Phase 4 mocks
@pytest.fixture()
def mock_razorpay(monkeypatch):
    """Razorpay SDK ke jagah fake order factory — tests offline.
    Response shape official SDK jaisa (id/amount/currency/status)."""
    import app.services.razorpay_service as rz

    seq = {"n": 0}

    def fake_create_order(amount, receipt=None, notes=None):
        seq["n"] += 1
        return {
            "id": f"order_test_{seq['n']:04d}",
            "entity": "order",
            "amount": int(amount),
            "currency": "INR",
            "receipt": receipt or "",
            "status": "created",
        }

    monkeypatch.setattr(rz, "create_order", fake_create_order)
    return seq


@pytest.fixture()
def mock_fcm(monkeypatch):
    """FCM push mock — 'invalid-token' ko invalid report karta hai
    (broadcast delete-path test ke liye). Return: sent batches ki list."""
    import app.services.fcm_service as fcm

    sent: list[dict] = []

    def fake_send(tokens, title, body, data=None):
        tokens = list(tokens)
        sent.append({"tokens": tokens, "title": title, "body": body, "data": data})
        return [t for t in tokens if t == "invalid-token"]

    monkeypatch.setattr(fcm, "send_to_tokens", fake_send)
    return sent


@pytest.fixture()
def make_user():
    """Factory: make_user('NURSE', '9999999999', password=..., **extra fields)."""

    def _make(role: str, phone: str, password: str | None = None, **extra) -> User:
        user = User(
            role=role,
            phone=phone,
            name=extra.pop("name", "Test User"),
            is_active=extra.pop("is_active", True),
            password_hash=hash_password(password) if password else None,
            **extra,
        )
        user.save()
        return user

    return _make


@pytest.fixture()
def api_login(client):
    """Helper: phone+password se token headers lao (assert ke saath)."""

    def _login(phone: str, password: str) -> dict[str, str]:
        r = client.post(
            "/auth/login-password",
            json={"phone": phone, "password": password},
        )
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    return _login


# ---------------------------------------------------------------- role factories
@pytest.fixture()
def make_nurse(make_user):
    def _make(
        phone: str = "9999999999",
        password: str = "Nurse@1234",
        verification: str = "APPROVED",
        signature_verified: bool = True,
        name: str = "Nurse Rani",
        **profile_extra,
    ):
        user = make_user(Role.NURSE, phone, password=password, name=name)
        profile = NurseProfile(
            user=user,
            verification_status=verification,
            digital_signature_verify=signature_verified,
            **profile_extra,
        ).save()
        return user, profile

    return _make


@pytest.fixture()
def make_patient(make_user):
    def _make(
        phone: str = "8888888888",
        password: str = "Patient@123",
        name: str = "Patient Kumar",
        **profile_extra,
    ):
        user = make_user(Role.PATIENT, phone, password=password, name=name)
        profile_extra.setdefault("age", 70)
        profile_extra.setdefault("gender", "MALE")
        profile = PatientProfile(user=user, name=name, **profile_extra).save()
        return user, profile

    return _make


@pytest.fixture()
def make_doctor(make_user):
    def _make(phone: str = "7777777777", password: str = "Doc@12345", name: str = "Dr. Sen"):
        user = make_user(Role.DOCTOR, phone, password=password, name=name)
        profile = DoctorProfile(user=user, specialization="General Medicine").save()
        return user, profile

    return _make


@pytest.fixture()
def make_relative(make_user):
    def _make(phone: str = "7000000000", password: str = "Rel@12345", name: str = "Relative Dev"):
        return make_user(Role.RELATIVE, phone, password=password, name=name)

    return _make


@pytest.fixture()
def make_staff(make_user):
    def _make(phone: str = "6555555555", password: str = "Staff@123", name: str = "Staff Suresh"):
        return make_user(Role.STAFF, phone, password=password, name=name)

    return _make


@pytest.fixture()
def make_duty():
    def _make(nurse_user, patient_profile, **extra):
        from app.services.nurse_service import utcnow

        defaults = dict(
            duty_type="10HR",
            shift="DAY",
            care_role="NURSING",
            ward="W1",
            room_no="101",
            price_perday=1000,
            duration_days=30,
            is_active=True,
            duty_start=utcnow(),
        )
        defaults.update(extra)
        return NurseDuty(nurse=nurse_user, patient=patient_profile, **defaults).save()

    return _make
