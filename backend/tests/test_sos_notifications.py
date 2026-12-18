"""Phase 4 — SOS (trigger, rate-limit 3/10min, ack/resolve state machine,
roles) + Notifications (token upsert, my/read, broadcast + invalid token delete)."""
from bson import ObjectId

from app.models.nurse import NurseLiveLocation
from app.models.ops import FCMToken, Notification, SOSAlert
from app.models.user import User

ADMIN = ("9000000001", "Admin@12345")
SOS_BODY = {"latitude": 26.9124, "longitude": 75.7873, "message": "Help!"}


def _trigger(client, h, **extra):
    body = dict(SOS_BODY)
    body.update(extra)
    return client.post("/sos/trigger", json=body, headers=h)


# ---------------------------------------------------------------- SOS
def test_sos_trigger_alert_and_admin_notification(
    client, api_login, make_nurse, mock_fcm
):
    nurse, _ = make_nurse()
    hn = api_login("9999999999", "Nurse@1234")
    r = _trigger(client, hn)
    assert r.status_code == 201, r.text
    alert_id = r.json()["alert_id"]

    alert = SOSAlert.objects(id=ObjectId(alert_id)).first()
    assert alert is not None
    assert alert.status == "OPEN"
    assert alert.user.id == nurse.id
    assert alert.latitude == 26.9124

    # default admin ko in-app notification gayi
    admin_user = User.objects(phone="9000000001").first()
    notes = Notification.objects(user=admin_user)
    assert notes.count() == 1
    assert "SOS" in notes.first().title
    # FCM batches recorded (mock)
    assert len(mock_fcm) == 1


def test_sos_rate_limit_429(client, api_login, make_nurse):
    make_nurse()
    hn = api_login("9999999999", "Nurse@1234")
    for i in range(3):
        assert _trigger(client, hn).status_code == 201
    r4 = _trigger(client, hn)
    assert r4.status_code == 429
    assert SOSAlert.objects().count() == 3  # 4th alert bani hi nahi


def test_sos_missing_location_422(client, api_login, make_nurse):
    make_nurse()
    hn = api_login("9999999999", "Nurse@1234")
    r = client.post("/sos/trigger", json={"message": "ambulance"}, headers=hn)
    assert r.status_code == 422


def test_sos_last_known_location_fallback(client, api_login, make_nurse):
    nurse, _ = make_nurse()
    NurseLiveLocation(nurse=nurse, lat=26.9, lng=75.7, accuracy=10).save()
    hn = api_login("9999999999", "Nurse@1234")
    r = client.post("/sos/trigger", json={"message": "no gps"}, headers=hn)
    assert r.status_code == 201, r.text
    alert = SOSAlert.objects(id=ObjectId(r.json()["alert_id"])).first()
    assert alert.latitude == 26.9 and alert.longitude == 75.7


def test_sos_ack_resolve_state_machine(client, api_login, make_nurse, make_doctor):
    """Legal: OPEN -> ACKNOWLEDGED -> RESOLVED; warna 409."""
    make_nurse()
    hn = api_login("9999999999", "Nurse@1234")
    alert_id = _trigger(client, hn).json()["alert_id"]
    h = api_login(*ADMIN)

    # OPEN par direct resolve -> 409
    assert client.post(
        f"/sos/admin/{alert_id}/resolve", headers=h
    ).status_code == 409

    # OPEN -> ACK
    assert client.post(
        f"/sos/admin/{alert_id}/acknowledge", headers=h
    ).status_code == 200
    # ACK dobara -> 409
    assert client.post(
        f"/sos/admin/{alert_id}/acknowledge", headers=h
    ).status_code == 409

    # ACK -> RESOLVED
    r = client.post(f"/sos/admin/{alert_id}/resolve", headers=h)
    assert r.status_code == 200
    alert = SOSAlert.objects(id=ObjectId(alert_id)).first()
    assert alert.status == "RESOLVED"
    assert alert.resolved_by is not None

    # RESOLVED par kuch bhi -> 409
    assert client.post(
        f"/sos/admin/{alert_id}/acknowledge", headers=h
    ).status_code == 409
    assert client.post(
        f"/sos/admin/{alert_id}/resolve", headers=h
    ).status_code == 409


def test_sos_roles(client, api_login, make_nurse, make_doctor):
    """List/ack/resolve: admin (perm) ya doctor; nurse 403."""
    make_nurse()
    hn = api_login("9999999999", "Nurse@1234")
    alert_id = _trigger(client, hn).json()["alert_id"]

    assert client.get("/sos/admin/list", headers=hn).status_code == 403

    _, _ = make_doctor()
    hd = api_login("7777777777", "Doc@12345")
    assert client.get("/sos/admin/list", headers=hd).status_code == 200
    # doctor acknowledge + resolve kar sakta hai
    assert client.post(
        f"/sos/admin/{alert_id}/acknowledge", headers=hd
    ).status_code == 200
    assert client.post(
        f"/sos/admin/{alert_id}/resolve", headers=hd
    ).status_code == 200

    # bina token ke -> 401
    assert client.get("/sos/admin/list").status_code == 401


# ---------------------------------------------------------------- notifications
def test_token_register_upsert_and_my(client, api_login, make_nurse):
    make_nurse()
    hn = api_login("9999999999", "Nurse@1234")

    r = client.post(
        "/notification/token",
        json={"token": "tok-device-1", "platform": "android"},
        headers=hn,
    )
    assert r.status_code == 200
    # upsert: dobara wahi token -> dobara row NAHI
    client.post("/notification/token", json={"token": "tok-device-1"}, headers=hn)
    assert FCMToken.objects().count() == 1

    # abhi koi notification nahi
    assert client.get("/notification/my", headers=hn).json()["total"] == 0


def test_broadcast_by_role_and_invalid_token_deleted(
    client, api_login, make_nurse, mock_fcm
):
    nurse, _ = make_nurse()
    hn = api_login("9999999999", "Nurse@1234")
    client.post("/notification/token", json={"token": "tok-good-1"}, headers=hn)
    client.post("/notification/token", json={"token": "invalid-token"}, headers=hn)
    assert FCMToken.objects(user=nurse).count() == 2

    h = api_login(*ADMIN)
    r = client.post(
        "/notification/admin/broadcast",
        json={"title": "Drill", "body": "Fire drill 5pm", "roles": ["NURSE"]},
        headers=h,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["targets"] == 1
    assert body["invalid_removed"] == 1

    # invalid token delete, valid bacha
    assert FCMToken.objects(token="invalid-token").count() == 0
    assert FCMToken.objects(token="tok-good-1").count() == 1

    # nurse ko in-app notification mili, admin ko nahi (role NURSE only)
    mine = client.get("/notification/my", headers=hn).json()
    assert mine["total"] == 1
    assert mine["items"][0]["title"] == "Drill"
    ha = api_login(*ADMIN)
    assert client.get("/notification/my", headers=ha).json()["total"] == 0

    # mock FCM ko bhi batch mila (500 batch rule service mein)
    assert len(mock_fcm) == 1
    assert mock_fcm[0]["tokens"] == ["tok-good-1", "invalid-token"]


def test_broadcast_default_all_active_users(client, api_login, make_nurse, mock_fcm):
    make_nurse()
    h = api_login(*ADMIN)
    r = client.post(
        "/notification/admin/broadcast",
        json={"title": "All hands", "body": "Maintenance 10pm"},
        headers=h,
    )
    assert r.status_code == 201
    assert r.json()["targets"] == 2  # admin + nurse (fresh_db mein bas yahi)


def test_broadcast_permission_and_empty_targets(client, api_login, make_nurse):
    make_nurse()
    hn = api_login("9999999999", "Nurse@1234")
    # nurse ke paas notifications permission nahi -> 403
    r = client.post(
        "/notification/admin/broadcast",
        json={"title": "x y", "body": "nope"},
        headers=hn,
    )
    assert r.status_code == 403

    h = api_login(*ADMIN)
    # koi target nahi (koi RELATIVE hi nahi) -> 400
    r2 = client.post(
        "/notification/admin/broadcast",
        json={"title": "x y", "body": "none", "roles": ["RELATIVE"]},
        headers=h,
    )
    assert r2.status_code == 400


def test_notification_read_scoping(client, api_login, make_nurse, make_staff):
    make_nurse()
    make_staff()
    hn = api_login("9999999999", "Nurse@1234")
    hs = api_login("6555555555", "Staff@123")
    h = api_login(*ADMIN)
    client.post(
        "/notification/admin/broadcast",
        json={"title": "Pay day", "body": "Salaries credited", "roles": ["NURSE"]},
        headers=h,
    )

    mine = client.get("/notification/my", headers=hn).json()
    assert mine["total"] == 1
    nid = mine["items"][0]["id"]

    # staff apni list mein dekhta hai (khali) — nurse ki read nahi kar sakta
    assert client.get("/notification/my", headers=hs).json()["total"] == 0
    assert client.post(f"/notification/{nid}/read", headers=hs).status_code == 404

    # nurse apni read karti hai
    assert client.post(f"/notification/{nid}/read", headers=hn).status_code == 200
    assert client.get("/notification/my", headers=hn).json()["items"][0]["is_read"] is True

    # read-all
    client.post(
        "/notification/admin/broadcast",
        json={"title": "Second", "body": "again", "roles": ["NURSE"]},
        headers=h,
    )
    assert client.post("/notification/read-all", headers=hn).json()["detail"].endswith(
        "marked read"
    )
    items = client.get("/notification/my", headers=hn).json()["items"]
    assert all(i["is_read"] for i in items)


def test_notification_pagination(client, api_login, make_nurse):
    make_nurse()
    hn = api_login("9999999999", "Nurse@1234")
    h = api_login(*ADMIN)
    for i in range(3):
        client.post(
            "/notification/admin/broadcast",
            json={"title": f"T{i} msg", "body": f"body {i}", "roles": ["NURSE"]},
            headers=h,
        )
    r = client.get("/notification/my", params={"page": 1, "page_size": 2}, headers=hn)
    body = r.json()
    assert body["total"] == 3 and len(body["items"]) == 2 and body["page"] == 1
