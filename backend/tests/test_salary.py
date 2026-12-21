"""Phase 4 — salary: PURE formula (4 cases), monthly generate idempotent,
advance request/approve/reject (ek hi PENDING), mark-paid mode+reference,
my-salary + payslip PDF (own-only scoping)."""
from datetime import date

from app.models.nurse import NurseAttendance, NurseConsent, NurseDuty, NurseSalary
from app.services.nurse_service import utcnow
from app.services.salary_service import calculate_salary, monthly_salary_base

ADMIN = ("9000000001", "Admin@12345")
NOW = utcnow()
MONTH = NOW.strftime("%Y-%m")


# ---------------------------------------------------------------- pure formula
def test_formula_full_month():
    """5 present days x ₹100/day = 50000 (koi advance nahi)."""
    c = calculate_salary(present_days=5, per_day_rate_paise=10000)
    assert c["base"] == 50000
    assert c["net"] == 50000


def test_formula_with_absences():
    """Absences billed nahi: sirf present days x rate."""
    c = calculate_salary(present_days=3, per_day_rate_paise=10000)
    assert c["base"] == 30000
    assert c["net"] == 30000


def test_formula_advance_deduction_bonus():
    """net = base - advance - deductions + bonus (saare PAISE)."""
    c = calculate_salary(
        present_days=5, per_day_rate_paise=10000,
        advance_paise=8000, deductions_paise=1000, bonus_paise=2000,
    )
    assert c["base"] == 50000
    assert c["net"] == 50000 - 8000 - 1000 + 2000  # 43000


def test_formula_zero():
    c = calculate_salary(present_days=0, per_day_rate_paise=10000)
    assert c["base"] == 0
    assert c["net"] == 0


def test_monthly_salary_is_prorated_by_calendar_days():
    assert monthly_salary_base(3100000, 15, 30) == 1550000
    assert monthly_salary_base(3100000, 31, 31) == 3100000
    assert monthly_salary_base(3100000, 0, 31) == 0


# ---------------------------------------------------------------- helpers
def _seed_nurse_salary_ready(make_nurse, make_patient, days=(1, 2), rate=40000):
    """Nurse + duty(rate paise) + attendance in CURRENT month."""
    nurse, _ = make_nurse()
    _, patient = make_patient()
    NurseDuty(
        nurse=nurse, patient=patient,
        duty_type="10HR", shift="DAY", care_role="NURSING",
        ward="W1", room_no="101", price_perday=rate, duration_days=30,
        is_active=True, duty_start=utcnow(),
    ).save()
    for d in days:
        NurseAttendance(
            nurse=nurse, date=date(NOW.year, NOW.month, d),
            punch_in_at=utcnow(), method="FACE",
        ).save()
    return nurse


def _generate(client, h, month=MONTH):
    r = client.post("/admin/salary/generate", json={"month": month}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- generate
def test_generate_monthly_idempotent(client, api_login, make_nurse, make_patient):
    nurse = _seed_nurse_salary_ready(make_nurse, make_patient)
    h = api_login(*ADMIN)

    out1 = _generate(client, h)
    assert out1["generated"] == 1 and out1["refreshed"] == 0

    # DOBARA generate = no duplicate, sirf earnings refresh
    out2 = _generate(client, h)
    assert out2["generated"] == 0 and out2["refreshed"] == 1
    assert NurseSalary.objects().count() == 1

    row = NurseSalary.objects(nurse=nurse, month=MONTH).first()
    assert row.base == 80000          # 2 days x 40000 paise
    assert row.net == 80000
    assert row.status == "PENDING"


def test_generate_prorates_verified_monthly_consent_salary(
    client, api_login, make_nurse, make_patient,
):
    nurse = _seed_nurse_salary_ready(make_nurse, make_patient, days=(1, 2))
    NurseConsent(
        nurse=nurse,
        salary=3_100_000,
        accepted_terms=True,
        accepted_duty=True,
        accepted_payment=True,
        admin_verified=True,
    ).save()
    _generate(client, api_login(*ADMIN))
    row = NurseSalary.objects(nurse=nurse, month=MONTH).first()
    calendar_days = (date(NOW.year + (NOW.month == 12), (NOW.month % 12) + 1, 1) - date(NOW.year, NOW.month, 1)).days
    expected = (3_100_000 * 2 + calendar_days // 2) // calendar_days
    assert row.base == expected
    assert row.net == expected


def test_generate_skips_nurses_without_attendance(client, api_login, make_nurse, make_patient):
    make_nurse()                      # attendance hi nahi
    h = api_login(*ADMIN)
    out = _generate(client, h)
    assert out["generated"] == 0
    assert NurseSalary.objects().count() == 0


# ---------------------------------------------------------------- advance
def test_advance_single_pending_only(client, api_login, make_nurse, make_patient):
    nurse = _seed_nurse_salary_ready(make_nurse, make_patient)
    h = api_login(*ADMIN)
    _generate(client, h)

    hn = api_login("9999999999", "Nurse@1234")
    r = client.post(
        "/nurse/salary/advance-request", json={"amount": 30000}, headers=hn
    )
    assert r.status_code == 200, r.text
    assert r.json()["salary"]["advance"] == 30000

    # DOOSRI request jab tak PENDING hai -> 409
    r2 = client.post(
        "/nurse/salary/advance-request", json={"amount": 5000}, headers=hn
    )
    assert r2.status_code == 409

    row = NurseSalary.objects(nurse=nurse, month=MONTH).first()
    assert row.advance == 30000                    # amount waisa hi
    assert row.net == 80000 - 30000                # 50000


def test_advance_approve_then_double_409(client, api_login, make_nurse, make_patient):
    nurse = _seed_nurse_salary_ready(make_nurse, make_patient)
    h = api_login(*ADMIN)
    _generate(client, h)
    hn = api_login("9999999999", "Nurse@1234")
    client.post(
        "/nurse/salary/advance-request", json={"amount": 30000}, headers=hn
    )
    row = NurseSalary.objects(nurse=nurse, month=MONTH).first()
    sid = str(row.id)

    r = client.post(f"/admin/salary/{sid}/advance-approve", headers=h)
    assert r.status_code == 200
    assert r.json()["salary"]["status"] == "APPROVED"

    # dobara approve (PENDING nahi) -> 409 ; reject bhi 409
    assert client.post(f"/admin/salary/{sid}/advance-approve", headers=h).status_code == 409
    assert client.post(f"/admin/salary/{sid}/advance-reject", headers=h).status_code == 409


def test_advance_reject_resets_and_rerequest_allowed(
    client, api_login, make_nurse, make_patient
):
    nurse = _seed_nurse_salary_ready(make_nurse, make_patient)
    h = api_login(*ADMIN)
    _generate(client, h)
    hn = api_login("9999999999", "Nurse@1234")
    client.post(
        "/nurse/salary/advance-request", json={"amount": 20000}, headers=hn
    )
    row = NurseSalary.objects(nurse=nurse, month=MONTH).first()

    r = client.post(f"/admin/salary/{row.id}/advance-reject", headers=h)
    assert r.status_code == 200
    assert r.json()["salary"]["status"] == "REJECTED"
    assert r.json()["salary"]["advance"] == 0      # reset

    # reject ke baad dobara request ALLOWED
    r2 = client.post(
        "/nurse/salary/advance-request", json={"amount": 10000}, headers=hn
    )
    assert r2.status_code == 200
    assert r2.json()["salary"]["advance"] == 10000


# ---------------------------------------------------------------- mark paid
def test_mark_paid_with_mode_and_reference(client, api_login, make_nurse, make_patient):
    nurse = _seed_nurse_salary_ready(make_nurse, make_patient)
    h = api_login(*ADMIN)
    _generate(client, h)
    row = NurseSalary.objects(nurse=nurse, month=MONTH).first()

    r = client.post(
        f"/admin/salary/{row.id}/mark-paid",
        json={"mode": "upi", "reference": "UTR-778899"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    body = r.json()["salary"]
    assert body["status"] == "PAID"
    assert body["payment_mode"] == "upi"
    assert body["payment_reference"] == "UTR-778899"

    # dobara mark-paid -> 409
    assert client.post(
        f"/admin/salary/{row.id}/mark-paid", json={"mode": "cash"}, headers=h
    ).status_code == 409


# ---------------------------------------------------------------- my + payslip
def test_my_salary_and_payslip_pdf(client, api_login, make_nurse, make_patient):
    nurse = _seed_nurse_salary_ready(make_nurse, make_patient)
    h = api_login(*ADMIN)
    _generate(client, h)

    hn = api_login("9999999999", "Nurse@1234")
    r = client.get("/nurse/salary/my", headers=hn)
    assert r.status_code == 200
    assert len(r.json()["salaries"]) == 1
    assert r.json()["salaries"][0]["net"] == 80000

    # payslip PDF (apni)
    rp = client.get(f"/api/nurse/salary/{MONTH}/payslip", headers=hn)
    assert rp.status_code == 200, rp.text
    assert rp.headers["content-type"] == "application/pdf"
    assert rp.content.startswith(b"%PDF")
    assert f"payslip-{MONTH}.pdf" in rp.headers.get("content-disposition", "")


def test_payslip_scoping(client, api_login, make_nurse, make_patient, make_staff):
    """Hamesha APNI payslip: doosri nurse (bina row) -> 404; staff -> 403."""
    _seed_nurse_salary_ready(make_nurse, make_patient)
    h = api_login(*ADMIN)
    _generate(client, h)

    # doosri nurse — row hi nahi (scope apni hi)
    make_nurse(phone="9999999988", name="Nurse Other")
    h2 = api_login("9999999988", "Nurse@1234")
    assert client.get(f"/api/nurse/salary/{MONTH}/payslip", headers=h2).status_code == 404

    # non-nurse role -> 403 (sirf nurse apni payslip)
    make_staff()
    hs = api_login("6555555555", "Staff@123")
    assert client.get(f"/api/nurse/salary/{MONTH}/payslip", headers=hs).status_code == 403
