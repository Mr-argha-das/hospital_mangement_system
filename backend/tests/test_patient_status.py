"""Patient tri-state status (OPEN/CLOSED/BLOCKED): list tabs + counts,
status filter, admin status change with is_active sync, legacy docs
(status field missing -> OPEN), toggle sync, audit."""
import re

from app.models.audit import AdminAuditLog
from app.models.patient import PatientProfile
from app.models.user import Role, User

ADMIN = ("9000000001", "Admin@12345")


def _csrf_from(html: str) -> str:
    m = re.search(r'name="_csrf" value="([^"]+)"', html)
    assert m, "csrf input not found"
    return m.group(1)


def _auth(client) -> str:
    r = client.get("/admin/login", follow_redirects=False)
    csrf = _csrf_from(r.text)
    r2 = client.post(
        "/admin/login",
        data={"phone": ADMIN[0], "password": ADMIN[1], "_csrf": csrf},
        follow_redirects=False,
    )
    assert r2.status_code == 302, r2.text
    page = client.get("/admin/")
    assert page.status_code == 200, page.text
    return _csrf_from(page.text)


def _patient(phone: str, name: str, status: str | None = None):
    u = User(role=Role.PATIENT, phone=phone, name=name, is_active=True).save()
    kwargs = {"user": u, "name": name}
    if status is not None:
        kwargs["status"] = status
    p = PatientProfile(**kwargs).save()
    return u, p


def test_status_change_open_closed_blocked(client):
    """OPEN -> CLOSED -> BLOCKED -> OPEN: status save + is_active sync + audit."""
    csrf = _auth(client)
    u, p = _patient("8866000001", "Tri State")
    assert (p.status or "OPEN") == "OPEN"

    # CLOSED: login rehta hai
    r = client.post(
        f"/admin/patients/{u.id}/status",
        data={"_csrf": csrf, "status": "CLOSED",
              "return_to": "/admin/patients"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    p.reload()
    u.reload()
    assert p.status == "CLOSED"
    assert u.is_active is True  # closed = discharge, login band nahi

    # BLOCKED: login off
    client.post(
        f"/admin/patients/{u.id}/status",
        data={"_csrf": csrf, "status": "BLOCKED"}, follow_redirects=False,
    )
    p.reload()
    u.reload()
    assert p.status == "BLOCKED"
    assert u.is_active is False

    # wapas OPEN: login on
    client.post(
        f"/admin/patients/{u.id}/status",
        data={"_csrf": csrf, "status": "OPEN"}, follow_redirects=False,
    )
    p.reload()
    u.reload()
    assert p.status == "OPEN"
    assert u.is_active is True

    # audit rows (module=patients, action=status_change)
    assert AdminAuditLog.objects(
        action="status_change", module="patients"
    ).count() == 3
    # hard delete nahi
    assert User.objects(phone="8866000001").count() == 1


def test_invalid_status_rejected(client):
    csrf = _auth(client)
    u, p = _patient("8866000002", "Bad Status")
    r = client.post(
        f"/admin/patients/{u.id}/status",
        data={"_csrf": csrf, "status": "BOGUS"}, follow_redirects=False,
    )
    assert r.status_code == 400
    p.reload()
    assert (p.status or "OPEN") == "OPEN"  # change nahi hua

    # invalid list filter bhi 400
    assert client.get(
        "/admin/patients", params={"status": "bogus"}
    ).status_code == 400


def test_list_tabs_counts_and_filter(client):
    """All/Open/Closed/Blocked tabs dikhte hain; filter sirf wahi row dikhata hai."""
    csrf = _auth(client)
    _patient("8866000011", "Alpha Open", status="OPEN")
    _patient("8866000012", "Beta Closed", status="CLOSED")
    _patient("8866000013", "Gamma Blocked", status="BLOCKED")

    page = client.get("/admin/patients")
    assert page.status_code == 200
    # tabs with live counts (seeded 3 + pehle se bane patients nahi —
    # counts exact nahi, tab presence + format pin karte hain)
    for pin in ("All (", "Active (", "Closed (", "Blocked (",
                "?status=OPEN", "?status=CLOSED", "?status=BLOCKED"):
        assert pin in page.text, pin
    # status labels row par
    assert "Active" in page.text and "Closed" in page.text and "Blocked" in page.text
    # reversible delete action is separate from case-status changes
    assert "/toggle" in page.text and "Delete" in page.text
    assert "Archive" not in page.text

    # filter: CLOSED tab sirf closed patient dikhata hai
    f = client.get("/admin/patients", params={"status": "CLOSED"})
    assert f.status_code == 200
    assert "Beta Closed" in f.text
    assert "Alpha Open" not in f.text
    assert "Gamma Blocked" not in f.text

    # OPEN tab legacy (status missing) patient ko bhi dikhata hai
    u, p = _patient("8866000014", "Legacy NoStatus")
    PatientProfile.objects(id=p.id).update(unset__status=True)
    p.reload()
    assert "status" not in p._data or p._data.get("status") in (None, "OPEN")
    o = client.get("/admin/patients", params={"status": "OPEN"})
    assert "Legacy NoStatus" in o.text
    # all tab par bhi dikhta hai
    assert "Legacy NoStatus" in client.get("/admin/patients").text


def test_archive_toggle_preserves_case_status(client):
    """Soft archive disables login without changing OPEN/CLOSED/BLOCKED case status."""
    csrf = _auth(client)
    u, p = _patient("8866000021", "Toggle Sync")

    # archive disables account but leaves case OPEN
    client.post(f"/admin/patients/{u.id}/toggle", data={"_csrf": csrf},
                follow_redirects=False)
    u.reload(); p.reload()
    assert u.is_active is False and p.is_archived is True and p.status == "OPEN"

    # restore account keeps case OPEN
    client.post(f"/admin/patients/{u.id}/toggle", data={"_csrf": csrf},
                follow_redirects=False)
    u.reload(); p.reload()
    assert u.is_active is True and p.is_archived is False and p.status == "OPEN"


def test_archived_view_is_separate_and_restore_preserves_closed_case(client):
    csrf = _auth(client)
    user, profile = _patient("8866000022", "Closed archived", status="CLOSED")
    response = client.post(
        f"/admin/patients/{user.id}/toggle",
        data={"_csrf": csrf, "return_to": "/admin/patients?archived=1"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["location"] == "/admin/patients?archived=1"
    user.reload(); profile.reload()
    assert user.is_active is False and profile.status == "CLOSED" and profile.is_archived
    assert user.phone not in client.get("/admin/patients?status=CLOSED").text
    archived = client.get("/admin/patients?archived=1")
    assert archived.status_code == 200 and user.phone in archived.text
    assert "Deleted" in archived.text and "Restore" in archived.text
    assert "Archive" not in archived.text

    client.post(
        f"/admin/patients/{user.id}/toggle",
        data={"_csrf": csrf, "return_to": "/admin/patients?archived=1"},
        follow_redirects=False,
    )
    user.reload(); profile.reload()
    assert user.is_active is True and profile.status == "CLOSED" and not profile.is_archived


def test_status_change_requires_csrf_and_permission(client, make_user):
    """CSRF + module guard dono lagte hain status POST par."""
    csrf = _auth(client)
    u, p = _patient("8866000031", "Guarded")

    # no csrf -> 403
    r = client.post(
        f"/admin/patients/{u.id}/status",
        data={"status": "CLOSED"}, follow_redirects=False,
    )
    assert r.status_code == 403
    p.reload()
    assert (p.status or "OPEN") == "OPEN"

    # restricted admin (patients module nahi) -> 403 Access Denied
    # pehle super-admin session logout, phir naya login + fresh csrf
    client.post("/admin/logout", data={"_csrf": csrf}, follow_redirects=False)
    restricted = make_user(
        Role.ADMIN, "8866000032", password="R@123456",
        name="No Patients", admin_permissions=["doctors"],
    )
    login_csrf = _csrf_from(client.get("/admin/login").text)
    r_login = client.post(
        "/admin/login",
        data={"phone": restricted.phone, "password": "R@123456",
              "_csrf": login_csrf},
        follow_redirects=False,
    )
    assert r_login.status_code == 302, r_login.text
    # restricted admin doctors page dekh sakta hai — wahan se fresh csrf
    csrf2 = _csrf_from(client.get("/admin/doctors").text)
    r2 = client.post(
        f"/admin/patients/{u.id}/status",
        data={"_csrf": csrf2, "status": "CLOSED"}, follow_redirects=False,
    )
    assert r2.status_code == 403
    p.reload()
    assert (p.status or "OPEN") == "OPEN"
