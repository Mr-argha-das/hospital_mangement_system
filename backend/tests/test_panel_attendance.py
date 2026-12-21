"""Phase 5 group (c) — attendance grid (present/absent/late), punches with
GPS map link + face score, manual correction (reason + audit), live duty map
(Leaflet local + live-data JSON + stale flags)."""
import re
from datetime import timedelta

from app.core.security import hash_password
from app.models.audit import AdminAuditLog
from app.models.nurse import (
    NurseAttendance,
    NurseDuty,
    NurseLiveLocation,
    NurseProfile,
)
from app.models.user import Role, User
from app.services.nurse_service import utcnow

ADMIN = ("9000000001", "Admin@12345")
TODAY = utcnow().date()
THIS_MONTH = TODAY.strftime("%Y-%m")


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
    assert _panel_login(client).status_code == 302
    page = client.get("/admin/")
    assert page.status_code == 200, page.text
    return _csrf_from(page.text)


def _make_nurse(phone="9844000001", name="Grid Nurse", shift="DAY"):
    user = User(
        role=Role.NURSE, phone=phone, name=name, is_active=True,
        password_hash=hash_password("Nurse@1234"),
    ).save()
    NurseProfile(user=user, verification_status="APPROVED").save()
    if shift:
        from app.models.patient import PatientProfile

        # nurse phone se unique patient phone (unique index trap avoid)
        patient = PatientProfile(
            user=User(
                role=Role.PATIENT, phone="8" + phone[1:], name="P"
            ).save(),
            name="Patient G", age=50, gender="MALE",
        ).save()
        NurseDuty(
            nurse=user, patient=patient, duty_type="10HR", shift=shift,
            care_role="NURSING", price_perday=40000, duration_days=365,
            is_active=True, duty_start=utcnow(),
        ).save()
    return user


# ---------------------------------------------------------------- grid
def test_grid_present_late_absent_cells(client):
    _auth(client)
    nurse = _make_nurse(phone="9844000011", shift="DAY")
    # aaj 08:00 punch -> PRESENT (DAY threshold 09:00)
    NurseAttendance(
        nurse=nurse, date=TODAY, punch_in_at=TODAY and utcnow().replace(
            hour=8, minute=0
        ),
        punch_out_at=utcnow().replace(hour=17, minute=0), method="FACE",
        face_score=0.93, latitude=26.9, longitude=75.7, accuracy=12,
    ).save()

    r = client.get(
        "/admin/attendance",
        params={"nurse_id": str(nurse.id), "month": THIS_MONTH},
    )
    assert r.status_code == 200, r.text
    assert f'cell-PRESENT" data-status="PRESENT" data-date="{TODAY.isoformat()}"' in r.text \
        or 'data-status="PRESENT"' in r.text
    assert "Present 1" in r.text

    # absent: koi din <= aaj bina attendance (agar mahine ka pehla din nahi)
    if TODAY.day > 1:
        assert 'data-status="ABSENT"' in r.text
        assert "Absent" in r.text


def test_grid_late_threshold_day_shift(client):
    """DAY shift: punch 10:00 (>=09:00) -> LATE."""
    _auth(client)
    nurse = _make_nurse(phone="9844000012", shift="DAY")
    NurseAttendance(
        nurse=nurse, date=TODAY,
        punch_in_at=utcnow().replace(hour=10, minute=5),
        method="FACE", face_score=0.9,
    ).save()
    r = client.get(
        "/admin/attendance",
        params={"nurse_id": str(nurse.id), "month": THIS_MONTH},
    )
    assert 'data-status="LATE"' in r.text
    assert "Late 1" in r.text


def test_punches_table_gps_map_link_and_face_score(client):
    _auth(client)
    nurse = _make_nurse(phone="9844000013", shift=None)
    NurseAttendance(
        nurse=nurse, date=TODAY, punch_in_at=utcnow(), method="FACE",
        face_score=0.912, latitude=26.9124, longitude=75.7873, accuracy=8,
    ).save()
    r = client.get(
        "/admin/attendance",
        params={"nurse_id": str(nurse.id), "month": THIS_MONTH},
    )
    assert r.status_code == 200
    assert "openstreetmap.org" in r.text          # GPS map link
    assert "0.912" in r.text                      # face score
    assert "mlat=26.9124" in r.text



def test_attendance_grid_shows_derived_work_time_and_month_total(client):
    _auth(client)
    nurse = _make_nurse(phone="9844000022", shift=None)
    punch_in = utcnow() - timedelta(hours=8)
    NurseAttendance(
        nurse=nurse,
        date=TODAY,
        punch_in_at=punch_in,
        punch_out_at=punch_in + timedelta(hours=7, minutes=25),
        method="FACE",
    ).save()

    response = client.get(
        "/admin/attendance",
        params={"nurse_id": str(nurse.id), "month": THIS_MONTH},
    )
    assert response.status_code == 200, response.text
    assert "7h 25m" in response.text
    assert "Worked this month" in response.text


def test_grid_unknown_nurse_404(client):
    _auth(client)
    r = client.get(
        "/admin/attendance",
        params={"nurse_id": "000000000000000000000000", "month": THIS_MONTH},
    )
    assert r.status_code == 404


# ---------------------------------------------------------------- correction
def test_correction_requires_reason(client):
    _auth(client)
    nurse = _make_nurse(phone="9844000021", shift=None)
    r = client.post(
        "/admin/attendance/correct",
        data={
            "_csrf": _csrf_from(client.get(
                "/admin/attendance",
                params={"nurse_id": str(nurse.id)},
            ).text),
            "nurse_id": str(nurse.id),
            "date": TODAY.isoformat(),
            "reason": "",
        },
        follow_redirects=False,
    )
    assert r.status_code == 400
    assert NurseAttendance.objects(nurse=nurse).count() == 0


def test_correction_creates_manual_row_with_audit(client):
    _auth(client)
    nurse = _make_nurse(phone="9844000022", shift=None)
    page = client.get(
        "/admin/attendance", params={"nurse_id": str(nurse.id)}
    )
    csrf = _csrf_from(page.text)
    r = client.post(
        "/admin/attendance/correct",
        data={
            "_csrf": csrf,
            "nurse_id": str(nurse.id),
            "date": TODAY.isoformat(),
            "punch_in": f"{TODAY.isoformat()}T09:15",
            "punch_out": f"{TODAY.isoformat()}T17:45",
            "reason": "missed punch — device issue",
        },
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    row = NurseAttendance.objects(nurse=nurse, date=TODAY).first()
    assert row is not None
    assert row.method == "MANUAL"
    assert row.punch_in_at.hour == 9 and row.punch_in_at.minute == 15

    audit = AdminAuditLog.objects(action="attendance_correct").first()
    assert audit is not None
    assert audit.module == "attendance"
    assert "missed punch" in audit.summary
    assert str(nurse.phone) in audit.summary


def test_correction_updates_existing_row(client):
    _auth(client)
    nurse = _make_nurse(phone="9844000023", shift=None)
    NurseAttendance(
        nurse=nurse, date=TODAY, punch_in_at=utcnow().replace(hour=7, minute=0),
        method="FACE",
    ).save()
    page = client.get("/admin/attendance", params={"nurse_id": str(nurse.id)})
    csrf = _csrf_from(page.text)
    r = client.post(
        "/admin/attendance/correct",
        data={
            "_csrf": csrf, "nurse_id": str(nurse.id),
            "date": TODAY.isoformat(),
            "punch_in": f"{TODAY.isoformat()}T08:45",
            "reason": "face failed first time",
        },
        follow_redirects=False,
    )
    assert r.status_code == 302
    row = NurseAttendance.objects(nurse=nurse, date=TODAY).first()
    assert row.method == "MANUAL"                  # correction ne method badla
    assert row.punch_in_at.hour == 8 and row.punch_in_at.minute == 45
    assert NurseAttendance.objects(nurse=nurse).count() == 1  # upsert, no dup


# ---------------------------------------------------------------- live map
def test_live_map_page_uses_local_leaflet(client):
    _auth(client)
    r = client.get("/admin/attendance/live-map")
    assert r.status_code == 200, r.text
    assert "/static/vendor/leaflet/leaflet.css" in r.text
    assert "/static/vendor/leaflet/leaflet.js" in r.text
    assert 'id="duty-map"' in r.text
    assert "/static/attendance_map.js" in r.text
    # CDN nahi (CSP 'self') — local vendor asset
    assert "unpkg.com" not in r.text and "cdnjs" not in r.text


def test_live_data_json_fresh_and_stale(client, make_patient):
    _auth(client)
    _, patient = make_patient(phone="8844000091", name="Live P")

    # fresh nurse: checked-in + abhi location
    fresh = _make_nurse(phone="9844000031", shift=None)
    NurseDuty(
        nurse=fresh, patient=patient, duty_type="10HR", shift="DAY",
        care_role="NURSING", price_perday=40000, duration_days=30,
        is_active=True, duty_start=utcnow(),
        check_in=utcnow(), check_out=None,
    ).save()
    NurseLiveLocation(nurse=fresh, lat=26.91, lng=75.78, accuracy=10).save()

    # stale nurse: location 11 minute purani (STALE_AFTER_SECONDS = 600)
    stale_n = _make_nurse(phone="9844000032", shift=None)
    NurseDuty(
        nurse=stale_n, patient=patient, duty_type="10HR", shift="DAY",
        care_role="NURSING", price_perday=40000, duration_days=30,
        is_active=True, duty_start=utcnow(),
        check_in=utcnow(), check_out=None,
    ).save()
    loc = NurseLiveLocation(nurse=stale_n, lat=26.92, lng=75.79, accuracy=30)
    loc.updated_at = utcnow() - timedelta(minutes=11)
    loc.save()

    r = client.get("/admin/attendance/live-data")
    assert r.status_code == 200
    data = r.json()
    assert data["count"] == 2
    by_phone = {d["phone"]: d for d in data["on_duty"]}
    assert by_phone["9844000031"]["stale"] is False
    assert by_phone["9844000032"]["stale"] is True
    assert by_phone["9844000031"]["location"]["lat"] == 26.91
    # biometric data kabhi nahi
    assert "embedding" not in r.text and "face_score" not in r.text


def test_live_data_requires_attendance_module(client, make_user):
    """Restricted admin (nurses only) -> live-data 403; attendance wala 200."""
    make_user(
        Role.ADMIN, "9777777766", password="Nurse@Perm2",
        name="Nurse Admin2", admin_permissions=["nurses"],
    )
    assert _panel_login(client, "9777777766", "Nurse@Perm2").status_code == 302
    r = client.get(
        "/admin/attendance/live-data", follow_redirects=False
    )
    assert r.status_code == 403

    client.cookies.clear()
    assert _panel_login(client).status_code == 302
    r2 = client.get("/admin/attendance/live-data")
    assert r2.status_code == 200
    assert "on_duty" in r2.json()
