"""Relative routes (request-access + permission-scoped patient-data)
and Medicine master routes (list/search any role, create/update admin only)."""
from app.core.config import settings
from app.core.security import create_access_token


def api_login_for(client, phone: str, password: str) -> dict[str, str]:
    r = client.post("/auth/login-password", json={"phone": phone, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ---------------------------------------------------------------- relative
def test_request_access_flow_and_duplicates(client, make_relative, make_patient):
    make_relative()  # phone 7000000000
    _, pprofile = make_patient()
    headers = api_login_for(client, "7000000000", "Rel@12345")

    # unknown patient -> 404
    r = client.post(
        "/relative/request-access",
        headers=headers,
        json={"patient_id": "507f1f77bcf86cd799439011", "permissions": ["vitals"]},
    )
    assert r.status_code == 404

    # valid -> PENDING
    r = client.post(
        "/relative/request-access",
        headers=headers,
        json={"patient_id": str(pprofile.id), "permissions": ["vitals", "notes"]},
    )
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "PENDING"
    access_id = r.json()["access_id"]

    # duplicate -> 409
    r = client.post(
        "/relative/request-access",
        headers=headers,
        json={"patient_id": str(pprofile.id), "permissions": ["vitals"]},
    )
    assert r.status_code == 409

    # invalid permission -> 422
    r = client.post(
        "/relative/request-access",
        headers=headers,
        json={"patient_id": str(pprofile.id), "permissions": ["salary"]},
    )
    assert r.status_code == 422

    # empty permissions -> 422
    r = client.post(
        "/relative/request-access",
        headers=headers,
        json={"patient_id": str(pprofile.id), "permissions": []},
    )
    assert r.status_code == 422

    # patient-data abhi PENDING hai -> 403
    r = client.get(
        "/relative/patient-data", headers=headers, params={"access_id": access_id}
    )
    assert r.status_code == 403
    assert "not approved" in r.json()["detail"].lower()


def test_patient_data_strictly_permission_scoped(
    client, make_relative, make_patient, make_nurse, make_duty
):
    rel_user = make_relative()  # 7000000000
    _, pprofile = make_patient()
    nurse_user, _ = make_nurse(phone="9999999999")
    make_duty(nurse_user, pprofile)

    # nurse vitals + note daalti hai
    nurse_headers = api_login_for(client, "9999999999", "Nurse@1234")
    client.post(
        f"/nurse/patients/{pprofile.id}/vitals",
        headers=nurse_headers,
        json={"bp": "130/85", "pulse": 76},
    )
    client.post(
        f"/nurse/patients/{pprofile.id}/notes",
        headers=nurse_headers,
        json={"content": "BP high in evening"},
    )

    # relative sirf vitals maangta hai
    rel_headers = api_login_for(client, "7000000000", "Rel@12345")
    r = client.post(
        "/relative/request-access",
        headers=rel_headers,
        json={"patient_id": str(pprofile.id), "permissions": ["vitals"]},
    )
    access_id = r.json()["access_id"]

    # admin APPROVE karega (Phase 5 ka flow — abhi seedha DB se)
    from app.models.patient import RelativeAccess

    access = RelativeAccess.objects(id=access_id).first()
    access.status = "APPROVED"
    access.save()

    r = client.get(
        "/relative/patient-data", headers=rel_headers, params={"access_id": access_id}
    )
    assert r.status_code == 200
    body = r.json()
    assert "vitals" in body          # allowed
    assert "notes" not in body       # allowed nahi — key hi nahi
    assert "profile" not in body
    assert "medications" not in body
    assert "documents" not in body
    assert len(body["vitals"]) == 1
    assert body["vitals"][0]["bp"] == "130/85"


def test_patient_data_others_access_404(client, make_relative, make_patient):
    make_relative()                          # 7000000000 (request karega)
    make_relative(phone="7000000011", name="Other Relative")  # doosra relative
    _, pprofile = make_patient()

    headers_a = api_login_for(client, "7000000000", "Rel@12345")
    r = client.post(
        "/relative/request-access",
        headers=headers_a,
        json={"patient_id": str(pprofile.id), "permissions": ["profile"]},
    )
    access_id = r.json()["access_id"]

    from app.models.patient import RelativeAccess

    access = RelativeAccess.objects(id=access_id).first()
    access.status = "APPROVED"
    access.save()

    # doosra relative is access_id ko nahi dekh sakta -> 404
    headers_b = api_login_for(client, "7000000011", "Rel@12345")
    r = client.get(
        "/relative/patient-data", headers=headers_b, params={"access_id": access_id}
    )
    assert r.status_code == 404

    # missing access_id -> 422
    r = client.get("/relative/patient-data", headers=headers_b)
    assert r.status_code == 422


def test_nurse_cannot_use_relative_routes(client, make_nurse):
    make_nurse(phone="9999999999")
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    r = client.post(
        "/relative/request-access",
        headers=headers,
        json={"patient_id": "507f1f77bcf86cd799439011", "permissions": ["vitals"]},
    )
    assert r.status_code == 403


# ---------------------------------------------------------------- medicine master
def _create_medicine(client, name, **extra):
    admin_headers = api_login_for(
        client, settings.DEFAULT_ADMIN_PHONE, settings.DEFAULT_ADMIN_PASSWORD
    )
    r = client.post("/md", headers=admin_headers, json={"name": name, **extra})
    assert r.status_code == 201, r.text
    return r.json()["medicine"]


def test_md_list_and_search_any_logged_in_role(client, make_nurse):
    _create_medicine(client, "Paracetamol 500mg", form="tablet")
    _create_medicine(client, "Amoxicillin 250mg", form="capsule")

    # nurse (koi bhi logged-in role) list/search kar sakta hai
    make_nurse(phone="9999999999")
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    r = client.get("/md", headers=headers)
    assert r.status_code == 200
    assert len(r.json()["medicines"]) == 2

    r = client.get("/md", headers=headers, params={"q": "paracetamol"})
    assert r.status_code == 200
    assert len(r.json()["medicines"]) == 1

    r = client.get("/md", headers=headers, params={"q": "zzz-no-match"})
    assert r.json()["medicines"] == []

    # bina token -> 401
    assert client.get("/md").status_code == 401


def test_md_create_update_admin_only(client, make_nurse):
    med = _create_medicine(client, "Cetirizine 10mg")

    # nurse create/update nahi kar sakta
    make_nurse(phone="9999999999")
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    r = client.post("/md", headers=headers, json={"name": "Sneaky Med"})
    assert r.status_code == 403
    r = client.put(f"/md/{med['id']}", headers=headers, json={"name": "Renamed"})
    assert r.status_code == 403

    # super admin update kar sakta hai
    admin_headers = api_login_for(
        client, settings.DEFAULT_ADMIN_PHONE, settings.DEFAULT_ADMIN_PASSWORD
    )
    r = client.put(
        f"/md/{med['id']}", headers=admin_headers, json={"strength": "10mg"}
    )
    assert r.status_code == 200
    assert r.json()["medicine"]["strength"] == "10mg"

    # unknown medicine -> 404
    r = client.put(
        "/md/507f1f77bcf86cd799439011", headers=admin_headers, json={"name": "X"}
    )
    assert r.status_code == 404

    # empty update -> 422
    r = client.put(f"/md/{med['id']}", headers=admin_headers, json={})
    assert r.status_code == 422


def test_md_restricted_admin_without_medicine_permission(client, make_user):
    restricted = make_user(
        "ADMIN",
        "7777777777",
        password="Admin@999",
        admin_permissions=["billing"],
    )
    headers = api_login_for(client, "7777777777", "Admin@999")
    r = client.post("/md", headers=headers, json={"name": "Blocked Med"})
    assert r.status_code == 403


def test_blocked_user_old_token_on_md(client, make_nurse):
    nurse_user, _ = make_nurse(phone="9999999999")
    token = create_access_token(nurse_user)
    nurse_user.bump_token_version()
    nurse_user.save()
    r = client.get("/md", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
