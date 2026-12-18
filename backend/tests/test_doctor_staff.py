"""Doctor routes (profile, my-patients, visits, prescribe) + Staff routes (apply/profile)."""
from app.core.config import settings
from app.models.doctor import DoctorVisit
from app.models.patient import PatientMedication


def api_login_for(client, phone: str, password: str) -> dict[str, str]:
    r = client.post("/auth/login-password", json={"phone": phone, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ---------------------------------------------------------------- doctor profile
def test_doctor_profile_lazy_create_and_update(client, make_doctor):
    make_doctor()  # phone 7777777777
    headers = api_login_for(client, "7777777777", "Doc@12345")

    r = client.get("/doctor/profile/me", headers=headers)
    assert r.status_code == 200
    assert r.json()["name"] == "Dr. Sen"

    r = client.put(
        "/doctor/profile/update",
        headers=headers,
        json={"specialization": "Neurology", "experience": "12 years"},
    )
    assert r.status_code == 200

    r = client.get("/doctor/profile/me", headers=headers)
    assert r.json()["specialization"] == "Neurology"

    # empty update -> 422
    r = client.put("/doctor/profile/update", headers=headers, json={})
    assert r.status_code == 422


# ---------------------------------------------------------------- visits
def test_visit_start_complete_history(client, make_doctor, make_patient):
    make_doctor()
    _, pprofile = make_patient()
    headers = api_login_for(client, "7777777777", "Doc@12345")

    # unknown patient -> 404
    r = client.post(
        "/doctor/visit/start",
        headers=headers,
        json={"patient_id": "507f1f77bcf86cd799439011"},
    )
    assert r.status_code == 404

    # start
    r = client.post(
        "/doctor/visit/start", headers=headers, json={"patient_id": str(pprofile.id)}
    )
    assert r.status_code == 201, r.text
    visit_id = r.json()["visit_id"]

    # doosri active visit -> 409
    r = client.post(
        "/doctor/visit/start", headers=headers, json={"patient_id": str(pprofile.id)}
    )
    assert r.status_code == 409

    # complete
    r = client.post("/doctor/visit/complete", headers=headers, json={"visit_id": visit_id})
    assert r.status_code == 200
    # dobara -> 409
    r = client.post("/doctor/visit/complete", headers=headers, json={"visit_id": visit_id})
    assert r.status_code == 409

    # history
    r = client.get(f"/doctor/visit/history/{pprofile.id}", headers=headers)
    assert r.status_code == 200
    assert len(r.json()["visits"]) == 1

    # unknown patient history -> 404
    r = client.get("/doctor/visit/history/507f1f77bcf86cd799439011", headers=headers)
    assert r.status_code == 404


def test_my_patients_scoped_per_doctor(client, make_doctor, make_patient):
    doc_a, _ = make_doctor(phone="7777777777")
    doc_b = None
    _, profile_a = make_patient(phone="8888888888", name="Patient A")
    _, profile_b = make_patient(phone="8888888877", name="Patient B")

    headers_a = api_login_for(client, "7777777777", "Doc@12345")
    # doctor A ne patient A ka visit liya
    r = client.post(
        "/doctor/visit/start", headers=headers_a, json={"patient_id": str(profile_a.id)}
    )
    assert r.status_code == 201

    r = client.get("/doctor/my-patients", headers=headers_a)
    ids = [p["patient_id"] for p in r.json()["patients"]]
    assert ids == [str(profile_a.id)]  # sirf visited

    # doctor B ke paas koi patient nahi
    from app.core.security import create_access_token
    from app.models.doctor import DoctorProfile
    from app.models.user import Role, User

    doc_b_user = User(
        role=Role.DOCTOR, phone="7777777766", name="Dr. Bose", is_active=True
    ).save()
    DoctorProfile(user=doc_b_user, specialization="Cardiology").save()
    # (password nahi diya — direct token se test kar rahe hain)
    headers_b = {"Authorization": f"Bearer {create_access_token(doc_b_user)}"}
    r = client.get("/doctor/my-patients", headers=headers_b)
    assert r.json()["patients"] == []
    # doctor B doctor A ke patient ki history nahi dekh sakta
    r = client.get(f"/doctor/visit/history/{profile_a.id}", headers=headers_b)
    assert r.status_code == 404


# ---------------------------------------------------------------- prescribe
def test_prescribe_from_master_and_freetext(client, make_doctor, make_patient):
    make_doctor()
    _, pprofile = make_patient()
    doc_headers = api_login_for(client, "7777777777", "Doc@12345")

    # medicine master create (super admin)
    admin_headers = api_login_for(
        client, settings.DEFAULT_ADMIN_PHONE, settings.DEFAULT_ADMIN_PASSWORD
    )
    r = client.post(
        "/md", headers=admin_headers, json={"name": "Paracetamol 500mg", "form": "tablet"}
    )
    assert r.status_code == 201, r.text
    medicine_id = r.json()["medicine"]["id"]

    # patient ko my-patients mein lane ke liye visit start
    r = client.post(
        "/doctor/visit/start", headers=doc_headers, json={"patient_id": str(pprofile.id)}
    )
    assert r.status_code == 201

    # prescribe: master id + free-text dono
    r = client.post(
        "/doctor/prescribe",
        headers=doc_headers,
        json={
            "patient_id": str(pprofile.id),
            "medications": [
                {"medicine_id": medicine_id, "dosage": "500mg", "frequency": "TDS"},
                {"medicine_name": "Custom Syrup 10ml", "frequency": "HS"},
            ],
        },
    )
    assert r.status_code == 201, r.text
    meds = r.json()["medications"]
    assert len(meds) == 2
    assert meds[0]["medicine_name"] == "Paracetamol 500mg"  # master se resolve

    from app.models.patient import PatientProfile
    from app.models.user import User as UserModel

    user = UserModel.objects(phone="8888888888").first()
    profile = PatientProfile.objects(user=user).first()
    assert PatientMedication.objects(patient=profile).count() == 2

    # unknown medicine -> 404
    r = client.post(
        "/doctor/prescribe",
        headers=doc_headers,
        json={
            "patient_id": str(pprofile.id),
            "medications": [{"medicine_id": "507f1f77bcf86cd799439011"}],
        },
    )
    assert r.status_code == 404

    # empty medications -> 422
    r = client.post(
        "/doctor/prescribe",
        headers=doc_headers,
        json={"patient_id": str(pprofile.id), "medications": []},
    )
    assert r.status_code == 422

    # item without source -> 422
    r = client.post(
        "/doctor/prescribe",
        headers=doc_headers,
        json={"patient_id": str(pprofile.id), "medications": [{"dosage": "10mg"}]},
    )
    assert r.status_code == 422


def test_prescribe_requires_visit_link(client, make_doctor, make_patient):
    make_doctor()
    _, pprofile = make_patient()  # visit start nahi kiya
    doc_headers = api_login_for(client, "7777777777", "Doc@12345")

    r = client.post(
        "/doctor/prescribe",
        headers=doc_headers,
        json={
            "patient_id": str(pprofile.id),
            "medications": [{"medicine_name": "Ibuprofen"}],
        },
    )
    assert r.status_code == 404  # my-patients mein nahi


def test_nurse_cannot_use_doctor_routes(client, make_nurse):
    make_nurse(phone="9999999999")
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    assert client.get("/doctor/my-patients", headers=headers).status_code == 403
    assert client.get("/doctor/profile/me", headers=headers).status_code == 403


# ---------------------------------------------------------------- staff
def test_staff_apply_profile_flow(client, make_staff):
    make_staff()  # phone 6555555555
    headers = api_login_for(client, "6555555555", "Staff@123")

    # apply se pehle profile nahi
    assert client.get("/staff/profile", headers=headers).status_code == 404

    r = client.post(
        "/staff/apply",
        headers=headers,
        json={"designation": "Ward Boy", "department": "IPD"},
    )
    assert r.status_code == 201, r.text

    # dobara apply -> 409
    r = client.post(
        "/staff/apply", headers=headers, json={"designation": "X", "department": "Y"}
    )
    assert r.status_code == 409

    r = client.get("/staff/profile", headers=headers)
    assert r.status_code == 200
    assert r.json()["designation"] == "Ward Boy"

    r = client.put(
        "/staff/profile", headers=headers, json={"department": "OPD"}
    )
    assert r.status_code == 200
    assert client.get("/staff/profile", headers=headers).json()["department"] == "OPD"

    # empty update -> 422
    assert client.put("/staff/profile", headers=headers, json={}).status_code == 422


def test_staff_profile_scoped_per_user(client, make_staff):
    make_staff(phone="6555555555")
    make_staff(phone="6555555544", name="Staff Sunita")
    headers_a = api_login_for(client, "6555555555", "Staff@123")
    headers_b = api_login_for(client, "6555555544", "Staff@123")

    client.post(
        "/staff/apply", headers=headers_a, json={"designation": "A", "department": "IPD"}
    )
    # B ne apply nahi kiya -> 404 (A ka profile B ko nahi dikhta)
    assert client.get("/staff/profile", headers=headers_b).status_code == 404


def test_doctor_cannot_use_staff_routes(client, make_doctor):
    make_doctor()
    headers = api_login_for(client, "7777777777", "Doc@12345")
    assert client.get("/staff/profile", headers=headers).status_code == 403
