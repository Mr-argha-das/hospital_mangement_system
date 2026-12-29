"""Phase 3: face enrollment, GPS punch rules, attendance/duty consistency,
rate limit, history, admin live map — sab MockFaceMatcher se."""
from datetime import datetime, timedelta

import pytest

from app.core.config import settings
from app.core.security import create_access_token
from app.models.nurse import (
    FacePunchLog,
    NurseAttendance,
    NurseDuty,
    NurseFaceTemplate,
    NurseLiveLocation,
)


def api_login_for(client, phone: str, password: str) -> dict[str, str]:
    r = client.post("/auth/login-password", json={"phone": phone, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def face_image():
    """Deterministic PNG base64 — same color = same bytes = same mock embedding."""
    import base64
    import io

    from PIL import Image

    def _make(color=(200, 30, 30)) -> str:
        img = Image.new("RGB", (80, 80), color)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return base64.b64encode(buf.getvalue()).decode()

    return _make


def _enroll(client, headers, image_b64):
    r = client.post(
        "/nurse/face/enroll", headers=headers, json={"images": [image_b64] * 6}
    )
    assert r.status_code == 200, r.text
    return r


def _punch_body(image_b64, action="in", lat=26.9124, lng=75.7873, accuracy=12, **extra):
    body = {
        "action": action,
        "image": image_b64,
        "latitude": lat,
        "longitude": lng,
        "accuracy": accuracy,
    }
    body.update(extra)
    return body


# ---------------------------------------------------------------- enrollment
def test_enroll_requires_exactly_6_images(client, make_nurse, face_image):
    make_nurse(phone="9999999999")
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    img = face_image()

    # 5 images -> 422
    r = client.post("/nurse/face/enroll", headers=headers, json={"images": [img] * 5})
    assert r.status_code == 422
    # 7 images -> 422
    r = client.post("/nurse/face/enroll", headers=headers, json={"images": [img] * 7})
    assert r.status_code == 422


def test_enroll_6_success_and_status(client, make_nurse, face_image):
    make_nurse(phone="9999999999")
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    img = face_image()

    # status before
    r = client.get("/nurse/face/status", headers=headers)
    assert r.json() == {"enrolled": False, "enrolled_at": None, "poses": 0}

    _enroll(client, headers, img)

    r = client.get("/nurse/face/status", headers=headers)
    body = r.json()
    assert body["enrolled"] is True
    assert body["poses"] == 6
    assert body["enrolled_at"] is not None
    # embeddings KABHI return nahi
    assert "embeddings" not in r.text
    assert "embeddings" not in (client.post(
        "/nurse/face/enroll", headers=headers, json={"images": [img] * 6}
    ).text)


def test_identity_embedding_engine_rejects_different_people(
    client, make_nurse, face_image, monkeypatch
):
    from app.services import face_service

    make_nurse(phone="9999999999")
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    class IdentityMatcher:
        supports_enrollment_consistency = True

        def embed(self, image_bytes):
            # Test-only identity stand-in: exact image bytes are the same identity.
            return [float(sum(image_bytes)), 1.0]

        def similarity(self, a, b):
            return 1.0 if a == b else 0.0

        def liveness_ok(self, image_bytes):
            return True

    monkeypatch.setattr(face_service, "get_face_matcher", lambda: IdentityMatcher())
    images = [face_image((200, 30, 30))] * 5 + [face_image((30, 30, 200))]
    r = client.post("/nurse/face/enroll", headers=headers, json={"images": images})
    assert r.status_code == 422
    assert "different people" in r.json()["detail"]


def test_enroll_accepts_pose_variant_vectors_from_pixel_engine(
    client, make_nurse, face_image, monkeypatch
):
    from app.services import face_service

    make_nurse(phone="9999999999")
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    class PoseSensitiveMatcher:
        supports_enrollment_consistency = False

        def embed(self, image_bytes):
            return [float(sum(image_bytes) % 251), 1.0]

        def similarity(self, a, b):
            return 0.0  # different poses look different to a pixel descriptor

        def liveness_ok(self, image_bytes):
            return True

    monkeypatch.setattr(face_service, "get_face_matcher", lambda: PoseSensitiveMatcher())
    images = [face_image((20 + i * 25, 60, 120)) for i in range(6)]

    r = client.post("/nurse/face/enroll", headers=headers, json={"images": images})
    assert r.status_code == 200, r.text
    assert r.json()["poses"] == 6


def test_enroll_invalid_image_422(client, make_nurse):
    make_nurse(phone="9999999999")
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    r = client.post(
        "/nurse/face/enroll", headers=headers, json={"images": ["not-base64!!"] * 6}
    )
    assert r.status_code == 422


def test_delete_enroll_then_punch_blocked(client, make_nurse, face_image, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    img = face_image()

    _enroll(client, headers, img)
    r = client.delete("/nurse/face/enroll", headers=headers)
    assert r.status_code == 200
    assert NurseFaceTemplate.objects(nurse=nurse_user).count() == 0

    # dobara delete -> 404
    assert client.delete("/nurse/face/enroll", headers=headers).status_code == 404

    # punch after delete -> clear error
    r = client.post("/nurse/face/punch", headers=headers, json=_punch_body(img))
    assert r.status_code == 403
    assert "enroll" in r.json()["detail"].lower()


def test_punch_before_enroll_clear_error(client, make_nurse, face_image, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")

    r = client.post("/nurse/face/punch", headers=headers, json=_punch_body(face_image()))
    assert r.status_code == 403
    assert "not enrolled" in r.json()["detail"]
    # failure logged
    assert FacePunchLog.objects(nurse=nurse_user, success=False).count() == 1


# ---------------------------------------------------------------- GPS rules
def test_punch_accuracy_worse_than_1000m_422(client, make_nurse, face_image, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    _enroll(client, headers, face_image())

    r = client.post(
        "/nurse/face/punch", headers=headers, json=_punch_body(face_image(), accuracy=1500)
    )
    assert r.status_code == 422
    assert "precise location" in r.json()["detail"].lower()
    log = FacePunchLog.objects(nurse=nurse_user, success=False).first()
    assert log.reason == "gps_accuracy_low"


def test_punch_missing_gps_422(client, make_nurse, face_image, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    _enroll(client, headers, face_image())

    r = client.post(
        "/nurse/face/punch",
        headers=headers,
        json={"action": "in", "image": face_image()},
    )
    assert r.status_code == 422
    log = FacePunchLog.objects(nurse=nurse_user, success=False).first()
    assert log.reason == "gps_missing"


def test_punch_outside_radius_rejected(client, make_nurse, face_image, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    # duty ke coordinates (Jaipur centre)
    make_duty(nurse_user, pprofile, latitude=26.9124, longitude=75.7873)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    _enroll(client, headers, face_image())

    # ~2.2 km door (0.02 deg lat ≈ 2.2 km) > 300m
    r = client.post(
        "/nurse/face/punch",
        headers=headers,
        json=_punch_body(face_image(), lat=26.9324, lng=75.7873),
    )
    assert r.status_code == 422
    assert "door" in r.json()["detail"]
    log = FacePunchLog.objects(nurse=nurse_user, success=False).first()
    assert log.reason == "outside_radius"


def test_punch_within_radius_success(client, make_nurse, face_image, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile, latitude=26.9124, longitude=75.7873)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    _enroll(client, headers, face_image())

    # ~55m door (0.0005 deg) — radius ke andar
    r = client.post(
        "/nurse/face/punch",
        headers=headers,
        json=_punch_body(face_image(), lat=26.9129, lng=75.7873),
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "success"
    assert body["action"] == "in"
    assert body["distance_m"] is not None and body["distance_m"] < 300
    assert body["face_score"] >= settings.FACE_MATCH_THRESHOLD
    assert "embeddings" not in r.text


# ---------------------------------------------------------------- face match + gates
def test_non_matching_face_rejected_and_logged(client, make_nurse, face_image, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    _enroll(client, headers, face_image((200, 30, 30)))  # insaan A

    r = client.post(
        "/nurse/face/punch",
        headers=headers,
        json=_punch_body(face_image((30, 30, 200))),  # insaan B
    )
    assert r.status_code == 403
    assert "match failed" in r.json()["detail"]
    log = FacePunchLog.objects(nurse=nurse_user, success=False).first()
    assert log.reason == "face_mismatch"
    assert log.score is not None and log.score < settings.FACE_MATCH_THRESHOLD


def test_unapproved_nurse_blocked_before_anything(client, make_nurse, face_image, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999", verification="PENDING")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    _enroll(client, headers, face_image())  # enroll allowed, punch gated

    r = client.post("/nurse/face/punch", headers=headers, json=_punch_body(face_image()))
    assert r.status_code == 403
    assert "not approved" in r.json()["detail"]
    log = FacePunchLog.objects(nurse=nurse_user, success=False).first()
    assert log.reason == "not_approved"


def test_punch_requires_active_duty(client, make_nurse, face_image):
    make_nurse(phone="9999999999")  # duty hi nahi
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    _enroll(client, headers, face_image())

    r = client.post("/nurse/face/punch", headers=headers, json=_punch_body(face_image()))
    assert r.status_code == 400
    assert "no active duty" in r.json()["detail"].lower()


# ---------------------------------------------------------------- state machine + aliases
def test_valid_in_then_out(client, make_nurse, face_image, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    duty = make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    _enroll(client, headers, face_image())

    r = client.post("/nurse/face/punch", headers=headers, json=_punch_body(face_image(), "in"))
    assert r.status_code == 200
    assert r.json()["action"] == "in"

    # face punch-in ne duty ko bhi checked-in kar diya (shared service)
    duty.reload()
    assert duty.check_in is not None

    r = client.post("/nurse/face/punch", headers=headers, json=_punch_body(face_image(), "out"))
    assert r.status_code == 200
    assert r.json()["action"] == "out"
    duty.reload()
    assert duty.check_out is not None

    att = NurseAttendance.objects(nurse=nurse_user).first()
    assert att.punch_in_at is not None and att.punch_out_at is not None
    assert att.method == "FACE"
    assert att.face_score >= settings.FACE_MATCH_THRESHOLD


def test_out_before_in_409(client, make_nurse, face_image, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    _enroll(client, headers, face_image())

    r = client.post("/nurse/face/punch", headers=headers, json=_punch_body(face_image(), "out"))
    assert r.status_code == 409
    log = FacePunchLog.objects(nurse=nurse_user, success=False).first()
    assert log.reason == "no_punch_in"


def test_double_in_409(client, make_nurse, face_image, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    _enroll(client, headers, face_image())

    assert client.post(
        "/nurse/face/punch", headers=headers, json=_punch_body(face_image(), "in")
    ).status_code == 200
    r = client.post("/nurse/face/punch", headers=headers, json=_punch_body(face_image(), "in"))
    assert r.status_code == 409
    log = FacePunchLog.objects(nurse=nurse_user, success=False).first()
    assert log.reason == "already_punched_in"


def test_action_aliases_422(client, make_nurse, face_image, make_patient, make_duty):
    make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    _enroll(client, headers, face_image())
    img = face_image()

    for bad in ["punch_in", "IN", "in ", "checkout"]:
        body = _punch_body(img, action="in")
        body["action"] = bad
        r = client.post("/nurse/face/punch", headers=headers, json=body)
        assert r.status_code == 422, f"alias '{bad}' accept ho gaya!"


# ---------------------------------------------------------------- rate limit
def test_sixth_failed_attempt_429(client, make_nurse, face_image, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    _enroll(client, headers, face_image((200, 30, 30)))  # insaan A enrolled

    wrong = _punch_body(face_image((30, 30, 200)))  # insaan B — hamesha mismatch
    for i in range(5):
        r = client.post("/nurse/face/punch", headers=headers, json=wrong)
        assert r.status_code == 403, f"attempt {i + 1}: {r.status_code}"

    # 6th attempt -> 429 (entry guard)
    r = client.post("/nurse/face/punch", headers=headers, json=wrong)
    assert r.status_code == 429
    # rate-limited attempt bhi logged
    assert FacePunchLog.objects(
        nurse=nurse_user, success=False, reason="rate_limited"
    ).count() == 1


# ---------------------------------------------------------------- history
def test_history_month_and_summary(client, make_nurse, face_image, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    _enroll(client, headers, face_image())

    # valid in + out
    client.post("/nurse/face/punch", headers=headers, json=_punch_body(face_image(), "in"))
    client.post("/nurse/face/punch", headers=headers, json=_punch_body(face_image(), "out"))
    # ek failed attempt bhi (wrong face)
    client.post(
        "/nurse/face/punch", headers=headers, json=_punch_body(face_image((1, 2, 3)), "in")
    )

    from app.services.nurse_service import utcnow

    month = utcnow().strftime("%Y-%m")
    r = client.get("/nurse/face/history", headers=headers, params={"month": month})
    assert r.status_code == 200
    body = r.json()
    assert body["month"] == month
    assert len(body["records"]) == 1
    rec = body["records"][0]
    assert rec["punch_in_at"] is not None and rec["punch_out_at"] is not None
    assert rec["method"] == "FACE"
    assert body["summary"]["days_present"] == 1
    assert body["summary"]["days_completed"] == 1
    assert body["summary"]["failed_attempts"] == 1
    # embeddings/audit internals kabhi nahi
    assert "embeddings" not in r.text

    # galat month format -> 422
    r = client.get("/nurse/face/history", headers=headers, params={"month": "2026-13"})
    assert r.status_code == 422
    r = client.get("/nurse/face/history", headers=headers, params={"month": "Jan2026"})
    assert r.status_code == 422


# ---------------------------------------------------------------- admin live map
def test_admin_live_map_stale_flag(client, make_nurse, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    duty = make_duty(nurse_user, pprofile)
    # checked-in manually
    headers_nurse = api_login_for(client, "9999999999", "Nurse@1234")
    assert client.post("/nurse/duty/check-in", headers=headers_nurse).status_code == 200

    # purani location (11 minute pehle) -> stale
    old = datetime.now().replace(microsecond=0) - timedelta(minutes=11)
    loc = NurseLiveLocation(nurse=nurse_user, lat=26.9, lng=75.7, accuracy=10)
    loc.updated_at = old
    loc.save()

    admin_headers = api_login_for(
        client, settings.DEFAULT_ADMIN_PHONE, settings.DEFAULT_ADMIN_PASSWORD
    )
    r = client.get("/admin/duty/live", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 1
    row = body["on_duty"][0]
    assert row["nurse_id"] == str(nurse_user.id)
    assert row["location"]["lat"] == 26.9
    assert row["stale"] is True  # 11 min > 10 min

    # fresh location -> stale False
    loc.updated_at = datetime.now().replace(microsecond=0)
    loc.save()
    r = client.get("/admin/duty/live", headers=admin_headers)
    assert r.json()["on_duty"][0]["stale"] is False

    # check-out ke baad list se gayab
    assert client.post("/nurse/duty/check-out", headers=headers_nurse).status_code == 200
    r = client.get("/admin/duty/live", headers=admin_headers)
    assert r.json()["count"] == 0

    # biometric data kabhi nahi
    assert "embeddings" not in r.text


def test_admin_live_requires_attendance_permission(client, make_user, make_nurse, make_patient, make_duty):
    # nurse khud nahi dekh sakta
    make_nurse(phone="9999999999")
    nurse_headers = api_login_for(client, "9999999999", "Nurse@1234")
    assert client.get("/admin/duty/live", headers=nurse_headers).status_code == 403

    # restricted admin jiske paas 'attendance' permission nahi
    restricted = make_user(
        "ADMIN", "7777777777", password="Admin@999", admin_permissions=["billing"]
    )
    restricted_headers = api_login_for(client, "7777777777", "Admin@999")
    assert client.get("/admin/duty/live", headers=restricted_headers).status_code == 403


# ---------------------------------------------------------------- duty ↔ face consistency
def test_manual_checkin_then_face_out(client, make_nurse, face_image, make_patient, make_duty):
    """Manual check-in + face punch-out — dono shared service se consistent."""
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    _enroll(client, headers, face_image())

    # manual check-in (attendance method=MANUAL)
    assert client.post("/nurse/duty/check-in", headers=headers).status_code == 200
    att = NurseAttendance.objects(nurse=nurse_user).first()
    assert att.punch_in_at is not None and att.method == "MANUAL"

    # face punch-in ab blocked (state machine)...
    r = client.post("/nurse/face/punch", headers=headers, json=_punch_body(face_image(), "in"))
    assert r.status_code == 409
    # ...par face punch-out chal sakta hai
    r = client.post("/nurse/face/punch", headers=headers, json=_punch_body(face_image(), "out"))
    assert r.status_code == 200
    att.reload()
    assert att.punch_out_at is not None
    assert att.method == "FACE"  # latest action wins (open question #5)


def test_face_in_marks_duty_and_manual_checkout_blocked(client, make_nurse, face_image, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    duty = make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    _enroll(client, headers, face_image())

    r = client.post("/nurse/face/punch", headers=headers, json=_punch_body(face_image(), "in"))
    assert r.status_code == 200

    # face punch-in ne duty check-in set kar di -> manual dobara check-in 409
    r = client.post("/nurse/duty/check-in", headers=headers)
    assert r.status_code == 409
    # manual check-out allowed (duty checked-in hai)
    r = client.post("/nurse/duty/check-out", headers=headers)
    assert r.status_code == 200
    duty.reload()
    assert duty.check_out is not None


# ---------------------------------------------------------------- privacy sweep
def test_no_embeddings_in_any_face_response(client, make_nurse, face_image, make_patient, make_duty):
    nurse_user, _ = make_nurse(phone="9999999999")
    _, pprofile = make_patient()
    make_duty(nurse_user, pprofile)
    headers = api_login_for(client, "9999999999", "Nurse@1234")
    img = face_image()

    responses = [
        client.post("/nurse/face/enroll", headers=headers, json={"images": [img] * 6}),
        client.get("/nurse/face/status", headers=headers),
        client.post("/nurse/face/punch", headers=headers, json=_punch_body(img, "in")),
        client.get(
            "/nurse/face/history",
            headers=headers,
            params={"month": datetime.now().strftime("%Y-%m")},
        ),
        client.get("/admin/duty/live", headers=api_login_for(
            client, settings.DEFAULT_ADMIN_PHONE, settings.DEFAULT_ADMIN_PASSWORD
        )),
    ]
    for r in responses:
        assert "embeddings" not in r.text, r.text[:200]
