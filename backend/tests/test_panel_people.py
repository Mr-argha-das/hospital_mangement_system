"""Phase 5 group (d) — patients/doctors/staff/relatives panel: create, edit,
activate/deactivate (soft), assign nurse/doctor, relative approve + permission
checkboxes, audit rows, module 403, pagination cap."""
import re

from app.core.security import hash_password, verify_password
from app.models.audit import AdminAuditLog
from app.models.doctor import DoctorProfile, DoctorVisit
from app.models.nurse import NurseDuty, NurseVisit
from app.models.patient import (
    PatientDailyNote, PatientMedication, PatientProfile, PatientVitals, RelativeAccess,
)
from app.models.staff import StaffProfile
from app.models.user import HospitalModel, Role, User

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


def _patient(phone="8855000001", name="Patient One"):
    u = User(role=Role.PATIENT, phone=phone, name=name, is_active=True).save()
    p = PatientProfile(user=u, name=name, age=60, gender="MALE").save()
    return u, p


# ================================================================ patients
def test_patient_view_shows_comprehensive_read_only_history(client):
    _auth(client)
    patient_user, profile = _patient(phone="8855001001", name="History Patient")
    nurse = User(role=Role.NURSE, phone="9855001001", name="Nurse History").save()
    doctor = User(role=Role.DOCTOR, phone="7755001001", name="Doctor History").save()
    NurseDuty(nurse=nurse, patient=profile, shift="DAY", care_role="NURSING",
              price_perday=125000, is_active=True).save()
    NurseVisit(nurse=nurse, patient=profile, status="COMPLETED",
               note="Patient comfortable").save()
    DoctorVisit(doctor=doctor, patient=profile, status="COMPLETED",
                notes="Follow-up planned").save()
    PatientMedication(patient=profile, medicine_name="Paracetamol", dosage="500 mg",
                      frequency="Twice daily", prescribed_by=doctor).save()
    PatientVitals(patient=profile, bp="120/80", pulse=72, spo2=98).save()
    PatientDailyNote(patient=profile, content="Eating well", recorded_by=nurse).save()

    response = client.get(f"/admin/patients/{patient_user.id}?view=1")
    assert response.status_code == 200, response.text
    for expected in (
        "History Patient", "Nurse duties", "Nurse History", "Nurse visits",
        "Patient comfortable", "Equipment", "Doctor visits", "Doctor History",
        "Follow-up planned", "Medicines", "Paracetamol", "500 mg", "Vitals",
        "120/80", "Care notes", "Eating well", "Edit patient",
    ):
        assert expected in response.text
    assert 'name="password"' not in response.text
    assert 'action="/admin/patients/' + str(patient_user.id) + '/assign-nurse' not in response.text


def test_patient_list_has_view_action_and_delete_wording(client):
    _auth(client)
    user, _ = _patient(phone="8855001002", name="List View Patient")
    response = client.get("/admin/patients")
    assert response.status_code == 200
    assert f'href="/admin/patients/{user.id}?view=1">View</a>' in response.text
    assert "Delete" in response.text
    assert "Archive" not in response.text


def test_patient_create_and_duplicate(client):
    csrf = _auth(client)
    r = client.post(
        "/admin/patients/create",
        data={"_csrf": csrf, "phone": "8855111111", "name": "New Patient",
              "age": "45", "gender": "FEMALE", "address": "Jaipur",
              "diagnosis": "fever", "father_husband": "A. Kumar",
              "relative_number": "9876543210", "alternative_number": "9123456780"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    u = User.objects(phone="8855111111").first()
    assert u is not None and u.role == Role.PATIENT
    assert r.headers["location"] == f"/admin/patients/{u.id}/setup"
    setup = client.get(r.headers["location"])
    assert setup.status_code == 200, setup.text
    for choice in ("Assign a care service", "Assign equipment", "Skip both and finish"):
        assert choice in setup.text
    p = PatientProfile.objects(user=u).first()
    assert p.age == 45 and p.diagnosis == "fever"
    assert p.father_husband == "A. Kumar"
    assert p.relative_number == "9876543210"
    assert p.alternative_number == "9123456780"
    assert AdminAuditLog.objects(action="create", module="patients").count() == 1
    assert u.password_hash is None  # blank optional field keeps OTP-only account

    # duplicate phone -> 409
    r2 = client.post(
        "/admin/patients/create",
        data={"_csrf": csrf, "phone": "8855111111", "name": "Dup"},
        follow_redirects=False,
    )
    assert r2.status_code == 409

    # galat phone -> 400
    r3 = client.post(
        "/admin/patients/create",
        data={"_csrf": csrf, "phone": "12345", "name": "Bad"},
        follow_redirects=False,
    )
    assert r3.status_code == 400


def test_patient_password_can_be_set_on_create_and_for_existing_account(client):
    csrf = _auth(client)
    page = client.get("/admin/patients")
    assert 'name="password"' in page.text
    assert "Login password (optional)" in page.text

    created = client.post(
        "/admin/patients/create",
        data={"_csrf": csrf, "phone": "8855111222", "name": "Password Patient",
              "password": "TestPass123"},
        follow_redirects=False,
    )
    assert created.status_code == 302, created.text
    user = User.objects(phone="8855111222").first()
    assert user.password_hash != "TestPass123"
    assert verify_password("TestPass123", user.password_hash)
    login = client.post("/auth/login-password", json={
        "phone": "8855111222", "password": "TestPass123",
    })
    assert login.status_code == 200, login.text

    # Imported/legacy account has no password; patient detail can set one.
    legacy, _ = _patient(phone="8855111333", name="Legacy Patient")
    detail = client.get(f"/admin/patients/{legacy.id}")
    assert 'name="password"' in detail.text
    updated = client.post(
        f"/admin/patients/{legacy.id}/update",
        data={"_csrf": csrf, "name": "Legacy Patient", "password": "TestPass123"},
        follow_redirects=False,
    )
    assert updated.status_code == 302, updated.text
    legacy.reload()
    assert verify_password("TestPass123", legacy.password_hash)
    login = client.post("/auth/login-password", json={
        "phone": "8855111333", "password": "TestPass123",
    })
    assert login.status_code == 200, login.text


def test_patient_create_rejects_short_optional_password(client):
    csrf = _auth(client)
    response = client.post(
        "/admin/patients/create",
        data={"_csrf": csrf, "phone": "8855111444", "name": "Short Password",
              "password": "short"},
        follow_redirects=False,
    )
    assert response.status_code == 400
    assert User.objects(phone="8855111444").first() is None


def test_patient_edit_and_deactivate_soft(client):
    csrf = _auth(client)
    u, p = _patient(phone="8855222222", name="Old Name")
    r = client.post(
        f"/admin/patients/{u.id}/update",
        data={"_csrf": csrf, "name": "New Name", "age": "70",
              "gender": "MALE", "address": "Ajmer", "diagnosis": "bp"},
        follow_redirects=False,
    )
    assert r.status_code == 302
    p.reload()
    u.reload()
    assert p.name == "New Name" and u.name == "New Name"  # user bhi sync
    assert AdminAuditLog.objects(action="update", module="patients").count() == 1

    # archive is soft and keeps the case status and user row intact
    r2 = client.post(
        f"/admin/patients/{u.id}/toggle",
        data={"_csrf": csrf}, follow_redirects=False,
    )
    assert r2.status_code == 302
    u.reload(); p.reload()
    assert u.is_active is False and p.is_archived is True
    assert p.status == "OPEN"
    assert User.objects(phone="8855222222").count() == 1  # hard delete NAHI
    assert AdminAuditLog.objects(action="archive", module="patients").count() == 1

    # restore account; case lifecycle remains unchanged
    client.post(f"/admin/patients/{u.id}/toggle", data={"_csrf": csrf},
                follow_redirects=False)
    u.reload(); p.reload()
    assert u.is_active is True and p.is_archived is False and p.status == "OPEN"


def test_patient_assign_nurse_and_doctor(client):
    csrf = _auth(client)
    u, p = _patient(phone="8855333333")
    nurse = User(role=Role.NURSE, phone="9855333333", name="N",
                 password_hash=hash_password("Nurse@1234")).save()
    from app.models.nurse import NurseProfile

    NurseProfile(user=nurse, verification_status="APPROVED").save()
    doc_user = User(role=Role.DOCTOR, phone="7755333333", name="Dr D").save()
    DoctorProfile(user=doc_user, specialization="MD").save()

    # assign nurse -> duty (audit module=patients)
    r = client.post(
        f"/admin/patients/{u.id}/assign-nurse",
        data={"_csrf": csrf, "nurse_id": str(nurse.id), "shift": "DAY",
              "care_role": "NURSING", "price_rupees": "500", "duration_days": "10"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    duty = NurseDuty.objects(patient=p).first()
    assert duty is not None and duty.price_perday == 50000
    assert AdminAuditLog.objects(action="assign_duty", module="patients").count() == 1

    # assign doctor -> ACTIVE DoctorVisit + audit
    r2 = client.post(
        f"/admin/patients/{u.id}/assign-doctor",
        data={"_csrf": csrf, "doctor_id": str(doc_user.id)},
        follow_redirects=False,
    )
    assert r2.status_code == 302, r2.text
    visit = DoctorVisit.objects(patient=p).first()
    assert visit is not None and visit.status == "ACTIVE"
    assert AdminAuditLog.objects(action="assign_doctor", module="patients").count() == 1

    # dobara same doctor -> 409
    r3 = client.post(
        f"/admin/patients/{u.id}/assign-doctor",
        data={"_csrf": csrf, "doctor_id": str(doc_user.id)},
        follow_redirects=False,
    )
    assert r3.status_code == 409


def test_patient_list_pagination_and_search(client):
    _auth(client)
    for i in range(30):
        _patient(phone=f"88559{i:05d}", name=f"P{i}")
    r = client.get("/admin/patients")
    assert r.status_code == 200
    assert r.text.count('?view=1">View</a>') == 25   # one View action per row on the default page
    r2 = client.get("/admin/patients", params={"q": "P7"})
    assert "8855900007" in r2.text
    assert "8855900008" not in r2.text


# ================================================================ doctors
def test_doctor_create_edit_toggle(client):
    csrf = _auth(client)
    hospital = HospitalModel(name="Jaipur General").save()
    second_hospital = HospitalModel(name="Ajmer Medical").save()
    r = client.post(
        "/admin/doctors/create",
        data={"_csrf": csrf, "phone": "7766111111", "name": "Dr New",
              "specialization": "Cardio", "qualification": "MD", "experience": "5 years",
              "hospital_id": str(hospital.id)},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    doc = User.objects(phone="7766111111").first()
    assert doc.role == Role.DOCTOR
    assert doc.hospital == hospital
    dp = DoctorProfile.objects(user=doc).first()
    assert dp.specialization == "Cardio"
    assert AdminAuditLog.objects(action="create", module="doctors").count() == 1

    r2 = client.post(
        f"/admin/doctors/{doc.id}/update",
        data={"_csrf": csrf, "name": "Dr Renamed", "specialization": "Neuro",
              "qualification": "MS", "experience": "9 years",
              "hospital_id": str(second_hospital.id)},
        follow_redirects=False,
    )
    assert r2.status_code == 302
    dp.reload()
    assert dp.specialization == "Neuro"
    doc.reload()
    assert doc.hospital == second_hospital
    detail = client.get(f"/admin/doctors/{doc.id}")
    assert "Ajmer Medical" in detail.text

    r3 = client.post(f"/admin/doctors/{doc.id}/toggle",
                     data={"_csrf": csrf}, follow_redirects=False)
    assert r3.status_code == 302
    doc.reload()
    assert doc.is_active is False
    assert AdminAuditLog.objects(action="deactivate", module="doctors").count() == 1


# ================================================================ staff
def test_staff_create_edit_toggle(client):
    csrf = _auth(client)
    r = client.post(
        "/admin/staff/create",
        data={"_csrf": csrf, "phone": "6677111111", "name": "Staff New",
              "designation": "Ward boy", "department": "Ops"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    s = User.objects(phone="6677111111").first()
    assert s.role == Role.STAFF
    sp = StaffProfile.objects(user=s).first()
    assert sp.designation == "Ward boy"
    assert AdminAuditLog.objects(action="create", module="staff").count() == 1

    client.post(f"/admin/staff/{s.id}/update",
                data={"_csrf": csrf, "name": "Staff Renamed",
                      "designation": "Nurse aid", "department": "Ward"},
                follow_redirects=False)
    sp.reload()
    assert sp.designation == "Nurse aid"

    client.post(f"/admin/staff/{s.id}/toggle", data={"_csrf": csrf},
                follow_redirects=False)
    s.reload()
    assert s.is_active is False


# ================================================================ relatives
def test_relative_create_and_approve_with_checkboxes(client):
    csrf = _auth(client)
    # relative user create
    r = client.post(
        "/admin/relatives/users/create",
        data={"_csrf": csrf, "phone": "7077111111", "name": "Rel One"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    rel = User.objects(phone="7077111111").first()
    assert rel.role == Role.RELATIVE
    assert AdminAuditLog.objects(action="create", module="relatives").count() == 1

    # access request seed (Phase-2 flow ka row)
    _, patient = _patient(phone="8855444444", name="Rel Patient")
    access = RelativeAccess(
        relative=rel, patient=patient, permissions=["profile"], status="PENDING",
    ).save()

    # bina checkbox -> 400
    r2 = client.post(
        f"/admin/relatives/access/{access.id}/approve",
        data={"_csrf": csrf}, follow_redirects=False,
    )
    assert r2.status_code == 400
    access.reload()
    assert access.status == "PENDING"

    # checkboxes ke saath approve -> APPROVED + permissions set + audit
    r3 = client.post(
        f"/admin/relatives/access/{access.id}/approve",
        data={"_csrf": csrf, "profile": "on", "vitals": "on"},
        follow_redirects=False,
    )
    assert r3.status_code == 302, r3.text
    access.reload()
    assert access.status == "APPROVED"
    assert set(access.permissions) == {"profile", "vitals"}
    audit = AdminAuditLog.objects(action="approve", module="relatives").first()
    assert audit is not None and "profile,vitals" in audit.summary

    # approved row ki permissions update (dobara save)
    r4 = client.post(
        f"/admin/relatives/access/{access.id}/approve",
        data={"_csrf": csrf, "notes": "on"},
        follow_redirects=False,
    )
    assert r4.status_code == 302
    access.reload()
    assert access.permissions == ["notes"]


def test_relative_password_create_and_reset(client):
    csrf = _auth(client)
    created = client.post(
        "/admin/relatives/users/create",
        data={"_csrf": csrf, "phone": "7077333333", "name": "Relative Login",
              "password": "TestPass123"},
        follow_redirects=False,
    )
    assert created.status_code == 302, created.text
    relative = User.objects(phone="7077333333").first()
    assert verify_password("TestPass123", relative.password_hash)
    assert client.post("/auth/login-password", json={
        "phone": "7077333333", "password": "TestPass123",
    }).status_code == 200

    # The relative users list includes an optional password-reset field.
    page = client.get("/admin/relatives")
    assert f"rel-password-{relative.id}" in page.text
    reset = client.post(
        f"/admin/relatives/users/{relative.id}/update",
        data={"_csrf": csrf, "name": "Relative Login", "password": "NewPass123"},
        follow_redirects=False,
    )
    assert reset.status_code == 302, reset.text
    relative.reload()
    assert verify_password("NewPass123", relative.password_hash)
    assert not verify_password("TestPass123", relative.password_hash)


def test_relative_user_toggle_and_update(client):
    csrf = _auth(client)
    rel = User(role=Role.RELATIVE, phone="7077222222", name="Rel Two",
               is_active=True).save()
    client.post(f"/admin/relatives/users/{rel.id}/update",
                data={"_csrf": csrf, "name": "Rel Renamed"},
                follow_redirects=False)
    rel.reload()
    assert rel.name == "Rel Renamed"

    client.post(f"/admin/relatives/users/{rel.id}/toggle",
                data={"_csrf": csrf}, follow_redirects=False)
    rel.reload()
    assert rel.is_active is False
    assert AdminAuditLog.objects(action="deactivate", module="relatives").count() == 1


# ================================================================ permissions
def test_restricted_admin_people_modules_403(client, make_user):
    """patients-only admin doctors/staff/relatives par 403 page."""
    make_user(
        Role.ADMIN, "9777777755", password="Pat@Perm1",
        name="Patient Admin", admin_permissions=["patients"],
    )
    _auth(client, "9777777755", "Pat@Perm1")
    for path in ("/admin/doctors", "/admin/staff", "/admin/relatives"):
        r = client.get(path, headers={"Accept": "text/html"},
                       follow_redirects=False)
        assert r.status_code == 403, path
        assert "Access Denied" in r.text
    # apna module OK
    assert client.get("/admin/patients").status_code == 200
