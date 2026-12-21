"""Data Import — stages b+c: cleaning, dry run, importer, idempotency,
rollback, flags, exclusions, PII masking, wizard flow, permissions.

Fixture workbook har quirk reproduce karta hai (spec list):
duplicate phones, invalid lengths, glued numbers, blank names, dangling
refs, closed/end anomalies, lead slash numbers, test data, never-sheets.
"""
import re
from datetime import date

import pytest

from app.core.config import settings
from app.models.audit import AdminAuditLog
from app.models.import_batch import ImportBatch
from app.models.nurse import NurseAttendance, NurseDuty, NurseProfile
from app.models.ops import Lead
from app.models.patient import PatientProfile
from app.models.user import Role, User
from app.services.import_service import importer
from app.services.import_service.cleaning import (
    import_phone,
    mask_for_csv,
    mask_value,
    split_lead_phones,
)
from app.services.import_service.dry_run import build_plan
from app.services.import_service.parser import parse_workbook
from app.services.import_service.sheets import detect_sheets
from tests.xlsx_fixtures import make_workbook_bytes

ADMIN = ("9000000001", "Admin@12345")


def _o(n: int) -> str:
    """n -> unique 24-char hex (Mongo ObjectId jaisa)."""
    return f"{n:024x}"


def quirk_workbook() -> bytes:
    return make_workbook_bytes({
        "user": [
            ["_id", "role", "phone", "name", "is_active"],
            [_o(1), "NURSE", "+91 98765 43210", "Sita", "True"],
            [_o(2), "PATIENT", "09123456789", "", "True"],       # blank name
            [_o(3), "PATIENT", "9123456789", "Dup Ravi", "True"],  # dup of b
            [_o(4), "ADMIN", "9000000002", "Boss", "True"],      # never
            [_o(5), "PATIENT", "12345", "Bad", "True"],          # 5-digit
            [_o(6), "PATIENT", "987654321", "Nine", "True"],     # 9-digit
            [_o(7), "PATIENT", "98765432109876543211", "Glued", "True"],
            [_o(8), "DOCTOR", "9000000010", "Dr Sen", "True"],
            [_o(9), "PATIENT", "9777777777", "Closed Pat", "True"],
            [_o(10), "PATIENT", "9666666666", "Future Pat", "True"],
            [_o(11), "PATIENT", "9555555555", "EBS Pat", "True"],
            [_o(12), "PATIENT", "9444444444", "ENS Pat", "True"],
            [_o(13), "NURSE", "9333333333", "Nurse Two", "True"],
        ],
        "patient_profile": [
            ["_id", "user", "name", "service_start", "service_end"],
            [_o(21), _o(2), "", None, None],                    # blank name
            [_o(22), _o(9), "Closed Pat", "2023-01-01", "2024-01-01"],
            [_o(23), _o(10), "Future Pat", "2023-01-01", "2099-01-01"],
            [_o(24), _o(11), "EBS Pat", "2024-06-01", "2024-01-01"],
            [_o(25), _o(12), "ENS Pat", None, "2024-01-01"],
            [_o(26), _o(99), "Orphan", None, None],              # dangling
        ],
        "nurse_profile": [
            ["_id", "user", "nurse_type", "aadhaar_number"],
            [_o(31), _o(1), "GNM", "1234 5678 9012"],
        ],
        "doctor_profile": [
            ["_id", "user", "specialization"],
            [_o(32), _o(8), "General Medicine"],
        ],
        "nurse_duty": [
            ["_id", "nurse", "patient", "duty_type", "shift",
             "care_role", "duty_start", "duty_end"],
            # valid: nurse a + CLOSED patient 2 (include ON par banega)
            [_o(41), _o(1), _o(22), "10HR", "DAY", "NURSING",
             "2024-01-01", "2024-01-05"],
            # dangling nurse
            [_o(42), _o(98), _o(22), "10HR", "DAY", "NURSING",
             "2024-01-01", "2024-01-05"],
            # dangling patient
            [_o(43), _o(1), _o(97), "10HR", "DAY", "NURSING",
             "2024-01-01", "2024-01-05"],
        ],
        "lead": [
            ["_id", "name", "phone", "status"],
            [_o(51), "Ravi", "9924216218/8238522877", "NEW"],
            [_o(52), "TEST-LEAD", "9011112222", "NEW"],
        ],
        "patient_bill": [
            ["_id", "patient", "bill_no", "total", "status"],
            [_o(61), _o(22), "WC-202401-0001", 100000, "PAID"],
        ],
        "pending_otp": [
            ["_id", "phone"],
            [_o(71), "9876543210"],
        ],
        "nurse_face_profiles": [
            ["_id", "nurse"],
            [_o(72), _o(1)],
        ],
        "README": [
            ["note"],
            ["export of old db"],
        ],
    })


def _all_matched(data: bytes) -> list[str]:
    return [d.name for d in detect_sheets(parse_workbook(data))
            if d.status == "matched"]


def _run_import(tmp_path, data: bytes, *, include_closed: bool = True,
                billing: bool = True, payments: bool = True) -> ImportBatch:
    p = tmp_path / "upload.xlsx"
    p.write_bytes(data)
    batch = ImportBatch(
        status=ImportBatch.STATUS_RUNNING,
        file_name="quirk.xlsx",
        file_hash="f" * 64,
        file_path=str(p),
        selected_sheets=_all_matched(data),
        include_closed=include_closed,
        billing_enabled=billing,
        payments_enabled=payments,
        created_by=User.objects(role=Role.ADMIN).first(),
        created_by_name="Super Admin",
    ).save()
    importer.run_batch(str(batch.id))
    batch.reload()
    return batch


# ================================================================ stage b
def test_dry_run_writes_nothing():
    data = quirk_workbook()
    before = {
        "users": User.objects.count(),
        "patients": PatientProfile.objects.count(),
        "duties": NurseDuty.objects.count(),
        "leads": Lead.objects.count(),
    }
    plan = build_plan(parse_workbook(data), include_closed=True,
                      billing_enabled=True, payments_enabled=True)
    assert User.objects.count() == before["users"]
    assert PatientProfile.objects.count() == before["patients"]
    assert NurseDuty.objects.count() == before["duties"]
    assert Lead.objects.count() == before["leads"]
    # plan sanity: creates > 0, errors > 0, admin skip, dup skip
    t = plan.totals
    assert t["create"] >= 15
    assert t["error"] >= 5        # bad phones + dangling refs
    assert t["skip"] >= 2         # admin + dup phone
    assert t["warning"] >= 2      # blank name + test data


def test_phone_cleaning_rules():
    assert import_phone("+91 98765 43210") == "9876543210"
    assert import_phone("098765-43210") == "9876543210"
    assert import_phone("09123456789") == "9123456789"
    assert import_phone("919876543210") == "9876543210"
    assert import_phone("987654321") is None          # 9 digit
    assert import_phone("987654321098") is None       # 12 digit
    assert import_phone("98765432109876543211") is None  # glued
    assert import_phone("12345") is None
    assert import_phone("5123456789") is None         # starts 5
    phone, alt = split_lead_phones("9924216218/8238522877")
    assert phone == "9924216218" and alt == ["8238522877"]


def test_none_text_values_are_null():
    """Spec: empty = blank ya text 'None' — error NAHI, null ho jata hai."""
    from app.services.import_service.dry_run import _age, _float_or_none
    assert _age("None") is None
    assert _age("") is None
    assert _age(None) is None
    assert _age("45") == 45.0
    assert _float_or_none("None") is None
    assert _float_or_none("  ") is None
    assert _float_or_none("12.5") == 12.5
    with pytest.raises(Exception):
        _age("abc")


def test_refs_resolve_via_profile_ids(tmp_path):
    """Spec rule 8: nurse ref = nurse_profile id, patient ref = user id
    dono chalte hain — canonical id par rewrite hota hai."""
    O = _o
    data = make_workbook_bytes({
        "user": [
            ["_id", "role", "phone", "name"],
            [O(1), "NURSE", "9876543210", "Sita"],
            [O(2), "PATIENT", "9123456789", "Ravi"],
        ],
        "nurse_profile": [
            ["_id", "user", "nurse_type"],
            [O(31), O(1), "GNM"],
        ],
        "patient_profile": [
            ["_id", "user", "name", "service_end"],
            [O(21), O(2), "Ravi", None],
        ],
        # attendance.nurse = PROFILE id (not user id)
        "nurse_attendance": [
            ["_id", "nurse", "date", "method"],
            [O(41), O(31), "2024-05-01", "FACE"],
        ],
        # vitals.patient = USER id (not profile id)
        "patient_vitals": [
            ["_id", "patient", "bp", "pulse"],
            [O(51), O(2), "120/80", "None"],
        ],
        # duty: nurse = profile id, patient = user id (dono alag)
        "nurse_duty": [
            ["_id", "nurse", "patient", "duty_type", "shift",
             "care_role", "duty_start", "duty_end", "latitude"],
            [O(61), O(31), O(2), "10HR", "DAY", "NURSING",
             "2024-05-01", "2024-05-05", "None"],
        ],
    })
    batch = _run_import(tmp_path, data)
    assert batch.status == ImportBatch.STATUS_DONE, batch.error_message
    assert batch.error_count == 0, batch.counters

    nurse_user = User.objects(phone="9876543210").first()
    patient_user = User.objects(phone="9123456789").first()
    profile = PatientProfile.objects(user=patient_user).first()

    att = NurseAttendance.objects.first()
    assert att is not None and att.nurse.id == nurse_user.id

    from app.models.patient import PatientVitals
    vit = PatientVitals.objects.first()
    assert vit is not None and vit.patient.id == profile.id
    assert vit.pulse is None                    # "None" text -> null

    duty = NurseDuty.objects.first()
    assert duty is not None
    assert duty.nurse.id == nurse_user.id       # profile id -> user rewrite
    assert duty.patient.id == profile.id        # user id -> profile rewrite
    assert duty.latitude is None


def test_masking_rules():
    assert mask_value("123456789012") == "****9012"
    assert mask_value(None) is None
    row = mask_for_csv({"phone": "9876543210",
                        "aadhaar_number": "123456789012",
                        "name": "Sita"})
    assert row["phone"] == "****3210"
    assert row["aadhaar_number"] == "****9012"
    assert row["name"] == "Sita"          # non-sensitive nahi


# ================================================================ stage c
def test_import_creates_and_links(tmp_path):
    data = quirk_workbook()
    batch = _run_import(tmp_path, data)
    assert batch.status == ImportBatch.STATUS_DONE, batch.error_message

    # users: a,b,h,i,j,k,l,m create (c dup, d admin, e/f/g invalid)
    users = User.objects(role__in=["NURSE", "PATIENT", "DOCTOR"])
    assert users.count() == 8
    assert User.objects(role=Role.ADMIN).count() == 1   # sirf default admin
    assert User.objects(phone="9000000002").count() == 0  # ADMIN nahi aaya
    assert User.objects(phone="987654321").count() == 0
    assert User.objects(phone="98765432109876543211").count() == 0

    # dup: first (b) wins, c skipped
    b_user = User.objects(phone="9123456789").first()
    assert b_user is not None
    assert User.objects(name="Dup Ravi").count() == 0

    # patients: 5 profiles (orphan row error)
    profiles = list(PatientProfile.objects)
    assert len(profiles) == 5
    closed = PatientProfile.objects(status="CLOSED")
    assert closed.count() == 3            # 2024-01-01 x3 (2,4,5)
    active = PatientProfile.objects(status="OPEN")
    assert active.count() == 2            # blank-name + future-end

    # future service_end -> still OPEN/Active
    future = PatientProfile.objects(name="Future Pat").first()
    assert future is not None and future.status == "OPEN"
    assert future.service_end == date(2099, 1, 1)

    # closed original dates kept (spec)
    cp = PatientProfile.objects(name="Closed Pat").first()
    assert cp.service_start == date(2023, 1, 1)
    assert cp.service_end == date(2024, 1, 1)

    # blank name: imported, NO fake name, warning present
    blank = PatientProfile.objects(user=b_user).first()
    assert blank is not None
    assert blank.name in (None, "")

    # duty: 1 valid (nurse a + closed patient 2), dangling x2 -> errors
    duties = list(NurseDuty.objects)
    assert len(duties) == 1
    nurse_user = User.objects(phone="9876543210").first()
    assert duties[0].nurse.id == nurse_user.id
    assert duties[0].patient.id == cp.id

    # nurse + doctor profiles linked
    assert NurseProfile.objects(user=nurse_user).count() == 1
    assert NurseProfile.objects.first().aadhaar_number == "1234 5678 9012"
    from app.models.doctor import DoctorProfile
    assert DoctorProfile.objects.count() == 1

    # lead split + test-data kept with warning
    ravi = Lead.objects(name="Ravi").first()
    assert ravi.phone == "9924216218"
    assert "8238522877" in (ravi.notes or "")
    assert Lead.objects(name="TEST-LEAD").count() == 1

    # never-sheets: koi docs nahi
    from app.models.nurse import NurseFaceTemplate
    assert NurseFaceTemplate.objects.count() == 0
    assert "pending_otp" not in (batch.counters or {})
    assert "nurse_face_profiles" not in (batch.counters or {})

    # warnings recorded (blank name + test lead)
    assert batch.warning_count >= 2
    assert batch.error_count >= 5


def test_reimport_zero_creates(tmp_path):
    data = quirk_workbook()
    b1 = _run_import(tmp_path, data)
    assert b1.created_count > 0
    users_before = User.objects.count()
    profiles_before = PatientProfile.objects.count()
    duties_before = NurseDuty.objects.count()

    # doosra batch, SAME file
    p = tmp_path / "upload2.xlsx"
    p.write_bytes(data)
    b2 = ImportBatch(
        status=ImportBatch.STATUS_RUNNING,
        file_name="quirk.xlsx",
        file_hash="f" * 64,
        file_path=str(p),
        selected_sheets=_all_matched(data),
        include_closed=True,
        billing_enabled=True,
        payments_enabled=True,
    ).save()
    importer.run_batch(str(b2.id))
    b2.reload()
    assert b2.status == ImportBatch.STATUS_DONE
    assert b2.created_count == 0, "re-upload must create ZERO new docs"
    assert User.objects.count() == users_before
    assert PatientProfile.objects.count() == profiles_before
    assert NurseDuty.objects.count() == duties_before


def test_merge_existing_user_blanks_filled(tmp_path):
    # live user jiska phone workbook mein hai, naam khali hai
    live = User(role=Role.NURSE, phone="9876543210", name=None).save()
    data = quirk_workbook()
    batch = _run_import(tmp_path, data)
    assert batch.status == ImportBatch.STATUS_DONE

    live.reload()
    assert live.name == "Sita"                    # blanks filled
    assert live.legacy_id is not None             # linked
    assert User.objects(phone="9876543210").count() == 1  # no dup
    assert batch.merged_count >= 1
    # merged user rollback par BACHA rehta hai (spec: merged never deleted)
    importer.rollback_batch(batch)
    assert User.objects(id=live.id).count() == 1


def test_include_closed_off_skips_with_dependants(tmp_path):
    data = quirk_workbook()
    batch = _run_import(tmp_path, data, include_closed=False)
    assert batch.status == ImportBatch.STATUS_DONE

    # closed patients (2,4,5) skipped -> sirf 2 bane
    assert PatientProfile.objects.count() == 2
    assert PatientProfile.objects(status="CLOSED").count() == 0
    # duty jiska patient closed tha -> dependent skip (patient nahi bana)
    # valid duty d1 patient=2 (closed) -> parent skipped -> duty nahi bana
    assert NurseDuty.objects.count() == 0
    # report counts skip mein closed + dependants
    assert batch.skipped_count >= 4


def test_billing_flag_off_skips_sheet(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "ADMIN_SHOW_BILLING", False)
    monkeypatch.setattr(settings, "ADMIN_SHOW_PAYMENTS", False)
    data = quirk_workbook()

    plan = build_plan(parse_workbook(data), include_closed=True,
                      billing_enabled=False, payments_enabled=False)
    bill_plan = next(sp for sp in plan.sheet_plans
                     if sp.name == "patient_bill")
    assert "billing/payments module is disabled" in bill_plan.note
    assert bill_plan.rows == []

    batch = _run_import(tmp_path, data, billing=False, payments=False)
    from app.models.money import PatientBill
    assert PatientBill.objects.count() == 0

    # flags ON par bill import hota hai
    batch2 = _run_import(tmp_path, data, billing=True, payments=True)
    from app.models.money import PatientBill as PB
    assert PB.objects.count() == 1
    assert batch2.created_count > 0


def test_pii_never_in_audit_or_report(tmp_path):
    data = quirk_workbook()
    batch = _run_import(tmp_path, data)

    # audit summaries: koi phone/aadhaar nahi
    for a in AdminAuditLog.objects:
        assert "9876543210" not in (a.summary or "")
        assert "123456789012" not in (a.summary or "")

    # report CSV: phone masked
    assert batch.report_path
    content = open(batch.report_path, encoding="utf-8").read()
    assert "9876543210" not in content        # raw phone nahi
    assert "****3210" in content or "9876543210" not in content
    assert "123456789012" not in content      # aadhaar raw nahi


def test_rollback_only_batch_created_and_refuses_live(tmp_path):
    data = quirk_workbook()
    batch = _run_import(tmp_path, data)
    assert batch.status == ImportBatch.STATUS_DONE
    users_before = User.objects.count()

    # live dependant (batch ke BAAD bani, batch mein nahi)
    nurse_user = User.objects(phone="9876543210").first()
    assert nurse_user is not None
    att = NurseAttendance(nurse=nurse_user, date=date.today(),
                          method="MANUAL").save()

    with pytest.raises(importer.RollbackRefused) as exc:
        importer.rollback_batch(batch)
    assert "NurseAttendance" in str(exc.value)
    assert User.objects.count() == users_before   # kuch delete nahi hua

    # live dependant hatao -> rollback chalta hai
    att.delete()
    deleted = importer.rollback_batch(batch)
    assert deleted > 0
    batch.reload()
    assert batch.status == ImportBatch.STATUS_ROLLED_BACK
    # imported users gaye, pre-existing (default admin) bache
    assert User.objects(phone="9876543210").count() == 0
    assert PatientProfile.objects.count() == 0
    assert NurseDuty.objects.count() == 0


def test_closed_patients_excluded_from_picker_and_kpi(tmp_path):
    data = quirk_workbook()
    _run_import(tmp_path, data)
    closed = PatientProfile.objects(status="CLOSED").first()
    assert closed is not None

    # 1) assign-duty picker query mein closed nahi
    ids = [str(p.id) for p in
           PatientProfile.objects(status__ne="CLOSED").order_by("name")]
    assert str(closed.id) not in ids

    # 2) Under-care KPI counts every active service window, not only patients
    # with a nurse duty; the closed patient must remain excluded.
    nurse_user = User.objects(phone="9876543210").first()
    NurseDuty(
        nurse=nurse_user, patient=closed,
        duty_type="10HR", shift="DAY", care_role="NURSING",
        duty_start=date(2024, 1, 1), duty_end=date(2024, 1, 5),
        is_active=True,
    ).save()
    from app.services.panel_dashboard_service import kpi_cards, parse_range
    admin = User.objects(role=Role.ADMIN).first()
    cards = kpi_cards(admin, parse_range("today"), False)
    val = int(next(c["value"] for c in cards if c["key"] == "patients"))
    expected_open = sum(
        1 for profile in PatientProfile.objects()
        if (profile.status or "OPEN") == "OPEN"
        and (profile.service_end is None or profile.service_end > date.today())
    )
    assert val == expected_open
    assert val > 0, "active service windows should count without nurse assignment"

    # 3) patients list filter CLOSED dikhata hai (tri-state tabs)
    #    (route test neeche UI flow mein)


def test_python_repr_json_and_tz_dates(tmp_path):
    """Old export: documents Python-repr (single quotes) + tz dates —
    dono ab import hote hain; end date <= aaj => CLOSED derived."""
    data = make_workbook_bytes({
        "user": [
            ["_id", "role", "phone", "name"],
            [_o(1), "PATIENT", "9123456789", "Ravi"],
        ],
        "patient_profile": [
            ["_id", "user", "name", "service_start", "service_end",
             "documents"],
            [_o(21), _o(1), "Ravi",
             "2023-01-01T00:00:00+00:00",       # tz suffix
             "2024-06-01T00:00:00.000Z",        # Z suffix + ms
             "[{'title': 'discharge', 'file_url': '/uploads/documents/x.pdf'}]"],
        ],
    })
    batch = _run_import(tmp_path, data)
    assert batch.status == ImportBatch.STATUS_DONE, batch.error_message
    assert batch.error_count == 0, batch.counters
    prof = PatientProfile.objects.first()
    assert prof is not None
    assert prof.service_start == date(2023, 1, 1)
    assert prof.service_end == date(2024, 6, 1)
    assert prof.status == "CLOSED"             # end <= aaj (2026) -> derived
    assert len(prof.documents) == 1
    assert prof.documents[0].title == "discharge"


# ================================================================ wizard flow
def _csrf_from(html: str) -> str:
    m = re.search(r'name="_csrf" value="([^"]+)"', html)
    assert m, "csrf input not found"
    return m.group(1)


def _panel_login(client):
    r = client.get("/admin/login", follow_redirects=False)
    csrf = _csrf_from(r.text)
    r2 = client.post("/admin/login",
                     data={"phone": ADMIN[0], "password": ADMIN[1],
                           "_csrf": csrf},
                     follow_redirects=False)
    assert r2.status_code == 302, r2.text
    page = client.get("/admin/")
    return _csrf_from(page.text)


def test_wizard_flow_upload_preview_report(client):
    csrf = _panel_login(client)
    data = quirk_workbook()

    # upload
    r = client.post(
        "/admin/import/upload",
        files={"file": ("quirk.xlsx", data,
                        "application/vnd.openxmlformats-officedocument"
                        ".spreadsheetml.sheet")},
        data={"_csrf": csrf},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    preview_url = r.headers["location"]
    assert "/admin/import/preview" in preview_url

    # preview: detect + dry run + confirm form
    page = client.get(preview_url)
    assert page.status_code == 200
    assert "Detected sheets" in page.text
    assert "Create" in page.text and "Error" in page.text
    assert "I have taken a backup" in page.text
    assert "OTP" in page.text            # no-password note
    batch_id = preview_url.split("id=")[1].split("&")[0]

    # start without backup tick -> blocked
    r = client.post(f"/admin/import/{batch_id}/start",
                    data={"_csrf": csrf, "confirm_text": "IMPORT"},
                    follow_redirects=False)
    assert r.status_code == 302
    assert "preview" in r.headers["location"]

    # start without IMPORT text -> blocked
    r = client.post(f"/admin/import/{batch_id}/start",
                    data={"_csrf": csrf, "backup_tick": "on",
                          "confirm_text": "yes"},
                    follow_redirects=False)
    assert "preview" in r.headers["location"]

    # real start (comma-list sheets — httpx repeated-key form nahi bhejta)
    sheets = _all_matched(data)
    form = {"_csrf": csrf, "backup_tick": "on", "confirm_text": "IMPORT",
            "include_closed": "on", "sheets": ",".join(sheets)}
    r = client.post(f"/admin/import/{batch_id}/start", data=form,
                    follow_redirects=False)
    assert r.status_code == 302, r.text
    assert r.headers["location"].endswith(f"/admin/import/{batch_id}")

    # report page (background task TestClient mein chal chuka hota hai)
    rep = client.get(f"/admin/import/{batch_id}")
    assert rep.status_code == 200
    assert "Import complete" in rep.text
    assert "Created" in rep.text

    # progress endpoint
    prog = client.get(f"/admin/import/{batch_id}/progress")
    assert prog.status_code == 200
    assert prog.json()["status"] == "DONE"

    # CSV report (creator/super-admin)
    csv_r = client.get(f"/admin/import/{batch_id}/report.csv")
    assert csv_r.status_code == 200
    assert "9876543210" not in csv_r.text     # phone masked

    # patients list: closed tab + SERVICE DATES (open/closed verify)
    page = client.get("/admin/patients?status=CLOSED")
    assert page.status_code == 200
    assert "Closed Pat" in page.text
    assert "Service start" in page.text
    assert "Service end (derived)" in page.text
    assert "\u2192 Closed" in page.text        # end date cell shows derivation
    page_all = client.get("/admin/patients")
    assert "no end date \u2192 Active" in page_all.text or \
           "(no end date" in page_all.text

    # detail page: service window + derived note
    m = re.search(r'/admin/patients/([0-9a-f]{24})', page.text)
    assert m, "patient detail link not found"
    detail = client.get(f"/admin/patients/{m.group(1)}")
    assert detail.status_code == 200
    assert "Service window" in detail.text
    assert "status CLOSED (derived)" in detail.text

    # report page: error details card (bina CSV download ke)
    assert "Error details" in rep.text

    # audit: upload/start/finish rows exist, PII free
    actions = {a.action for a in AdminAuditLog.objects}
    assert "import_upload" in actions
    assert "import_start" in actions
    for a in AdminAuditLog.objects:
        assert "9876543210" not in (a.summary or "")


def test_wizard_rejects_bad_files(client):
    csrf = _panel_login(client)

    # non-xlsx
    r = client.post("/admin/import/upload",
                    files={"file": ("old.xlsm", b"PK\x03\x04xx",
                                    "application/octet-stream")},
                    data={"_csrf": csrf}, follow_redirects=False)
    assert r.status_code == 302
    assert "preview" not in r.headers["location"]

    # corrupt zip with .xlsx name
    r = client.post("/admin/import/upload",
                    files={"file": ("bad.xlsx", b"garbage-bytes-here",
                                    "application/octet-stream")},
                    data={"_csrf": csrf}, follow_redirects=False)
    assert r.status_code == 302
    assert "preview" not in r.headers["location"]


def test_restricted_admin_403_and_csrf_required(client):
    # restricted admin WITHOUT imports module
    restricted = User(
        role=Role.ADMIN, phone="9666666666",
        name="Restricted", admin_permissions=["nurses"],
    ).save()
    from app.core.security import hash_password
    restricted.password_hash = hash_password("Restricted@1")
    restricted.save()

    r = client.get("/admin/login", follow_redirects=False)
    csrf = _csrf_from(r.text)
    client.post("/admin/login",
                data={"phone": restricted.phone,
                      "password": "Restricted@1", "_csrf": csrf},
                follow_redirects=False)

    assert client.get("/admin/import").status_code == 403
    assert client.get("/admin/import/template/leads.xlsx").status_code == 403

    # CSRF missing -> 403 (router-level guard)
    # (super-admin session alag client par nahi — pehle logout)
    client.cookies.clear()
    csrf = _panel_login(client)
    r = client.post("/admin/import/upload",
                    files={"file": ("x.xlsx", b"PK\x03\x04",
                                    "application/octet-stream")},
                    follow_redirects=False)     # no _csrf
    assert r.status_code == 403


def test_template_downloads(client):
    csrf = _panel_login(client)
    for kind in ("nurses", "patients", "doctors", "leads"):
        r = client.get(f"/admin/import/template/{kind}.xlsx")
        assert r.status_code == 200, kind
        assert r.content[:2] == b"PK"
        assert kind in r.headers["content-disposition"]


def test_route_coverage_imports():
    from app.services.permission_map import module_for_path
    assert module_for_path("/admin/import") == "imports"
    assert module_for_path("/admin/import/preview") == "imports"
    assert module_for_path("/admin/import/abc/start") == "imports"
    assert module_for_path("/admin/import/template/nurses.xlsx") == "imports"
    from app.core.permissions import ADMIN_MODULES
    assert "imports" in ADMIN_MODULES
    from app.services.permission_map import MODULE_PATHS, menu_for
    assert MODULE_PATHS["imports"] == "/admin/import"
