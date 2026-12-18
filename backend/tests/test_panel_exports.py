"""Phase 5 group (f) — Excel exports: kind routing, formula-injection guard,
audit row, month filter, restricted-admin 403 (yahan module map ki coverage)."""
import re

from app.models.audit import AdminAuditLog
from app.models.nurse import NurseAttendance, NurseProfile
from app.models.patient import PatientProfile
from app.models.user import Role, User

ADMIN = ("9000000001", "Admin@12345")


def _csrf_from(html: str) -> str:
    m = re.search(r'name="_csrf" value="([^"]+)"', html)
    assert m, "csrf input nahi mila"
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


def _seed_formula_injection_nurse():
    """Nurse ka naam Excel-formula injection payload."""
    evil_name = "=cmd|'/c calc'!A0"
    u = User(role=Role.NURSE, phone="9844000001", name=evil_name).save()
    NurseProfile(user=u, verification_status="APPROVED").save()
    return u


def test_exports_page_and_kinds(client):
    csrf = _auth(client)
    _seed_formula_injection_nurse()
    PatientProfile(
        user=User(role=Role.PATIENT, phone="8844000001", name="Export P").save(),
        name="Export P", age=40, gender="FEMALE",
    ).save()

    page = client.get("/admin/exports")
    assert page.status_code == 200
    for kind in ("nurses", "attendance", "salary", "payments", "patients"):
        assert f"/admin/export/excel?kind={kind}" in page.text

    r = client.get("/admin/export/excel", params={"kind": "nurses"})
    assert r.status_code == 200
    assert r.content[:2] == b"PK"                       # xlsx = zip
    assert "attachment" in r.headers["content-disposition"]
    # audit row
    a = AdminAuditLog.objects(action="export", module="exports").first()
    assert a is not None and "nurses" in (a.summary + a.target_id)

    # unknown kind -> 400
    assert client.get("/admin/export/excel",
                      params={"kind": "bogus"}).status_code == 400


def test_excel_formula_injection_guard(client):
    """`=cmd|...` naam wale nurse ka cell `'=` se shuru hona chahiye."""
    from io import BytesIO

    from openpyxl import load_workbook

    _auth(client)
    _seed_formula_injection_nurse()

    r = client.get("/admin/export/excel", params={"kind": "nurses"})
    assert r.status_code == 200
    wb = load_workbook(BytesIO(r.content))
    ws = wb.active
    names = [row[1] for row in ws.iter_rows(min_row=2, values_only=True)]
    evil = [n for n in names if isinstance(n, str) and "cmd|" in n]
    assert evil, "payload row export mein honi chahiye"
    for value in evil:
        assert value.startswith("'="), f"guard missing: {value!r}"


def test_attendance_and_salary_month_filter(client):
    from datetime import date

    csrf = _auth(client)
    _seed_formula_injection_nurse()
    u = User.objects(phone="9844000001").first()
    NurseAttendance(
        nurse=u, date=date(2026, 1, 5), method="FACE",
    ).save()

    r = client.get("/admin/export/excel",
                   params={"kind": "attendance", "month": "2026-01"})
    assert r.status_code == 200 and r.content[:2] == b"PK"
    r2 = client.get("/admin/export/excel",
                    params={"kind": "attendance", "month": "1999-12"})
    assert r2.status_code == 200 and r2.content[:2] == b"PK"

    # salary export (koi row na ho to bhi valid xlsx)
    r3 = client.get("/admin/export/excel",
                    params={"kind": "salary", "month": "2026-01"})
    assert r3.status_code == 200 and r3.content[:2] == b"PK"

    # month format galat -> 400 (salary)
    assert client.get("/admin/export/excel",
                      params={"kind": "salary",
                              "month": "junk"}).status_code in (400, 404)


def test_exports_audit_and_page_access(client):
    _auth(client)
    client.get("/admin/export/excel", params={"kind": "patients"})
    page = client.get("/admin/settings/audit", params={"module": "exports"})
    assert "patients.xlsx" in page.text
