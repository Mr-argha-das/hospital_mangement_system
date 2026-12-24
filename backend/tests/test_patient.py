"""Patient routes: profile, vitals history (ordering + scoping), notes,
medications, documents CRUD, nurses list, role guards."""
from datetime import datetime

from app.models.patient import PatientVitals


def api_login_for(client, phone: str, password: str) -> dict[str, str]:
    r = client.post("/auth/login-password", json={"phone": phone, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ---------------------------------------------------------------- profile
def test_profile_view_lazy_creates_and_update(client, make_patient):
    make_patient()  # phone 8888888888
    headers = api_login_for(client, "8888888888", "Patient@123")

    r = client.get("/patient/profile/view", headers=headers)
    assert r.status_code == 200
    assert r.json()["profile"]["name"] == "Patient Kumar"

    r = client.put(
        "/patient/profile/update",
        headers=headers,
        json={"age": 71, "diagnosis": "Post-stroke physio", "address": "Jaipur",
              "father_husband": "R. Kumar", "relative_number": "9876543210",
              "alternative_number": "9123456780"},
    )
    assert r.status_code == 200

    r = client.get("/patient/profile/view", headers=headers)
    body = r.json()["profile"]
    assert body["age"] == 71
    assert body["diagnosis"] == "Post-stroke physio"
    assert body["father_husband"] == "R. Kumar"
    assert body["relative_number"] == "9876543210"
    assert body["alternative_number"] == "9123456780"

    # validation
    r = client.put("/patient/profile/update", headers=headers, json={"age": -5})
    assert r.status_code == 422


def test_patient_cannot_use_nurse_or_doctor_routes(client, make_patient):
    make_patient()
    headers = api_login_for(client, "8888888888", "Patient@123")
    assert client.get("/nurse/patients", headers=headers).status_code == 403
    assert client.get("/doctor/my-patients", headers=headers).status_code == 403


# ---------------------------------------------------------------- vitals history
def test_vitals_history_scoped_and_ordered_desc(client, make_nurse, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    patient_a, profile_a = make_patient(phone="8888888888")
    patient_b, profile_b = make_patient(phone="8888888877", name="Other Patient")
    make_duty(nurse_user, profile_a)

    nurse_headers = api_login_for(client, "9999999999", "Nurse@1234")
    base = f"/nurse/patients/{profile_a.id}"

    # 3 vitals create karo
    created_ids = []
    for i in range(3):
        r = client.post(
            f"{base}/vitals",
            headers=nurse_headers,
            json={"bp": f"12{i}/80", "pulse": 70 + i},
        )
        assert r.status_code == 201, r.text
        created_ids.append(r.json()["vitals"]["id"])

    # doosre patient par bhi ek vital (ye iski history mein NAHI aana chahiye)
    from app.models.patient import PatientVitals as PV

    other = PV(patient=profile_b, bp="999/99", recorded_by=nurse_user).save()

    # recorded_at override karo (deterministic ordering)
    for i, vid in enumerate(created_ids):
        v = PV.objects(id=vid).first()
        v.recorded_at = datetime(2026, 1, 1 + i, 10, 0)  # Jan1, Jan2, Jan3
        v.save()

    # patient khud padhta hai — naya pehle (desc)
    patient_headers = api_login_for(client, "8888888888", "Patient@123")
    r = client.get("/patient/vitals/history", headers=patient_headers)
    assert r.status_code == 200
    items = r.json()["vitals"]
    assert [x["id"] for x in items] == [created_ids[2], created_ids[1], created_ids[0]]
    assert str(other.id) not in [x["id"] for x in items]  # doosra patient bahar
    assert items[0]["bp"] == "122/80"


def test_notes_and_medication_lists(client, make_nurse, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    nurse_headers = api_login_for(client, "9999999999", "Nurse@1234")

    client.post(
        f"/nurse/patients/{pprofile.id}/notes",
        headers=nurse_headers,
        json={"content": "Slept well"},
    )
    client.post(
        f"/nurse/patients/{pprofile.id}/medications",
        headers=nurse_headers,
        json={"medicine_name": "Aspirin 75mg", "frequency": "OD"},
    )

    patient_headers = api_login_for(client, "8888888888", "Patient@123")
    r = client.get("/patient/note/list", headers=patient_headers)
    assert len(r.json()["notes"]) == 1
    assert r.json()["notes"][0]["content"] == "Slept well"

    r = client.get("/patient/medication/list", headers=patient_headers)
    assert r.json()["medications"][0]["medicine_name"] == "Aspirin 75mg"


def test_vitals_validation_422(client, make_nurse, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    base = f"/nurse/patients/{pprofile.id}/vitals"

    assert client.post(base, headers=headers, json={}).status_code == 422
    assert client.post(base, headers=headers, json={"temperature": "hot"}).status_code == 422
    # sirf non-core fields (other/urine) — abhi bhi 422, core measurement chahiye
    assert client.post(base, headers=headers, json={"urine": "normal"}).status_code == 422
    # core field ke saath OK
    assert client.post(base, headers=headers, json={"spo2": 98}).status_code == 201


# ---------------------------------------------------------------- documents
def test_documents_crud(client, make_patient):
    make_patient()
    headers = api_login_for(client, "8888888888", "Patient@123")

    r = client.post(
        "/patient/me/documents",
        headers=headers,
        json={"title": "Discharge summary", "file_url": "https://cdn/doc1.pdf"},
    )
    assert r.status_code == 201, r.text
    doc_id = r.json()["document"]["doc_id"]

    r = client.get("/patient/me/documents", headers=headers)
    assert len(r.json()["documents"]) == 1

    r = client.put(
        f"/patient/me/documents/{doc_id}",
        headers=headers,
        json={"title": "Discharge summary v2"},
    )
    assert r.status_code == 200
    assert r.json()["document"]["title"] == "Discharge summary v2"

    r = client.delete(f"/patient/me/documents/{doc_id}", headers=headers)
    assert r.status_code == 200
    assert client.get("/patient/me/documents", headers=headers).json()["documents"] == []

    # dobara delete -> 404
    assert client.delete(f"/patient/me/documents/{doc_id}", headers=headers).status_code == 404
    # empty update -> 422
    r = client.put(f"/patient/me/documents/{doc_id}", headers=headers, json={})
    assert r.status_code == 422


def test_patient_cannot_touch_others_document(client, make_patient):
    _, profile_a = make_patient(phone="8888888888")
    make_patient(phone="8888888877", name="Other Patient")
    # A ka document
    from app.models.patient import PatientDocument

    doc = PatientDocument(title="A docs", file_url="https://cdn/a.pdf")
    profile_a.documents.append(doc)
    profile_a.save()

    headers_b = api_login_for(client, "8888888877", "Patient@123")
    # B ke paas apne profile mein ye doc nahi -> 404
    r = client.delete(f"/patient/me/documents/{doc.doc_id}", headers=headers_b)
    assert r.status_code == 404


# ---------------------------------------------------------------- nurses list
def test_nurses_list_assigned_only_no_secrets(client, make_nurse, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999", name="Nurse Rani")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)

    headers = api_login_for(client, "8888888888", "Patient@123")
    r = client.get("/patient/nurses/list", headers=headers)
    assert r.status_code == 200
    nurses = r.json()["nurses"]
    assert len(nurses) == 1
    assert nurses[0]["name"] == "Nurse Rani"
    assert nurses[0]["phone"] == "9999999999"  # contact chahiye patient ko
    # list endpoint par koi secret nahi
    lowered = r.text.lower()
    assert "aadhaar" not in lowered
    assert "bank" not in lowered
    assert "password" not in lowered
