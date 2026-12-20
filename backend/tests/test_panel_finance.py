"""Phase 5 group (e) — panel salary (generate/adjust/pay/advance/payslip PDF),
billing (generate ₹→paise/finalize/mark-paid/PDF/filters), payments history
filters + joining-fee setting, module 403s."""
import re
from datetime import date

from app.models.audit import AdminAuditLog
from app.models.money import AllPaymentsHistory, PatientBill
from app.models.nurse import NurseAttendance, NurseDuty, NurseProfile, NurseSalary
from app.models.patient import PatientProfile
from app.models.settings import SiteSettings, get_site_settings
from app.models.user import Role, User
from app.services.nurse_service import utcnow

ADMIN = ("9000000001", "Admin@12345")
NOW = utcnow()
MONTH = NOW.strftime("%Y-%m")


def _csrf_from(html: str) -> str:
    m = re.search(r'name="_csrf" value="([^"]+)"', html)
    assert m, "csrf input not found"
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


def _seed_nurse_salary(phone="9866000001"):
    nurse = User(
        role=Role.NURSE, phone=phone, name="Fin Nurse", is_active=True,
    ).save()
    NurseProfile(user=nurse, verification_status="APPROVED").save()
    patient = PatientProfile(
        user=User(role=Role.PATIENT, phone="8866000001", name="FP").save(),
        name="Fin Patient", age=60, gender="MALE",
    ).save()
    NurseDuty(
        nurse=nurse, patient=patient, duty_type="10HR", shift="DAY",
        care_role="NURSING", price_perday=40000, duration_days=365,
        is_active=True, duty_start=NOW,
    ).save()
    for d in (1, 2):
        NurseAttendance(
            nurse=nurse, date=date(NOW.year, NOW.month, d),
            punch_in_at=NOW.replace(hour=9, minute=0), method="FACE",
        ).save()
    return nurse, patient


def _make_patient(phone="8866111111", name="Bill Patient"):
    u = User(role=Role.PATIENT, phone=phone, name=name).save()
    p = PatientProfile(user=u, name=name, age=55, gender="FEMALE").save()
    return u, p


# ================================================================ salary
def test_salary_generate_adjust_pay_flow(client):
    csrf = _auth(client)
    _seed_nurse_salary()

    # generate (idempotent)
    r = client.post(
        "/admin/salary/generate-month", data={"_csrf": csrf, "month": MONTH},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    row = NurseSalary.objects(month=MONTH).first()
    assert row is not None and row.base == 80000

    # page rows + actions render
    page = client.get("/admin/salary", params={"month": MONTH})
    assert page.status_code == 200
    assert "Fin Nurse" in page.text and "generate-month" in page.text

    # adjust: ₹10.50 deductions + ₹20 bonus -> PAISE + net recompute + audit
    r2 = client.post(
        f"/admin/salary/{row.id}/adjust",
        data={"_csrf": csrf, "deductions": "10.5", "bonus": "20"},
        follow_redirects=False,
    )
    assert r2.status_code == 302, r2.text
    row.reload()
    assert row.deductions == 1050
    assert row.bonus == 2000
    assert row.net == 80000 - 0 - 1050 + 2000   # 70950
    assert AdminAuditLog.objects(action="adjust", module="salary").count() == 1

    # mark paid (panel path /pay — API /mark-paid se alag)
    r3 = client.post(
        f"/admin/salary/{row.id}/pay",
        data={"_csrf": csrf, "mode": "UPI", "reference": "UTR-778"},
        follow_redirects=False,
    )
    assert r3.status_code == 302, r3.text
    row.reload()
    assert row.status == "PAID"
    assert row.payment_mode == "UPI" and row.payment_reference == "UTR-778"
    assert AdminAuditLog.objects(action="mark_paid", module="salary").count() == 1

    # dobara pay -> 409 (service rule)
    r4 = client.post(
        f"/admin/salary/{row.id}/pay",
        data={"_csrf": csrf, "mode": "CASH"}, follow_redirects=False,
    )
    assert r4.status_code == 409


def test_salary_advance_approve_reject_panel(client):
    csrf = _auth(client)
    nurse, _ = _seed_nurse_salary(phone="9866000002")
    client.post(
        "/admin/salary/generate-month", data={"_csrf": csrf, "month": MONTH},
        follow_redirects=False,
    )
    row = NurseSalary.objects(nurse=nurse, month=MONTH).first()
    row.advance = 30000
    row.status = "PENDING"
    row.save()

    r = client.post(
        f"/admin/salary/{row.id}/approve-advance",
        data={"_csrf": csrf}, follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    row.reload()
    assert row.status == "APPROVED"
    assert AdminAuditLog.objects(action="advance_approve").count() == 1
    # dobara approve -> 409
    assert client.post(
        f"/admin/salary/{row.id}/approve-advance",
        data={"_csrf": csrf}, follow_redirects=False,
    ).status_code == 409

    # reject flow (nayi row par)
    row2 = NurseSalary(
        nurse=nurse, month="2099-01", status="PENDING", advance=5000,
        base=0, net=-5000,
    ).save()
    r2 = client.post(
        f"/admin/salary/{row2.id}/reject-advance",
        data={"_csrf": csrf}, follow_redirects=False,
    )
    assert r2.status_code == 302
    row2.reload()
    assert row2.status == "REJECTED" and row2.advance == 0
    assert AdminAuditLog.objects(action="advance_reject").count() == 1


def test_admin_payslip_pdf_download(client):
    csrf = _auth(client)
    nurse, _ = _seed_nurse_salary(phone="9866000003")
    client.post(
        "/admin/salary/generate-month", data={"_csrf": csrf, "month": MONTH},
        follow_redirects=False,
    )
    r = client.get(
        "/admin/salary/payslip",
        params={"nurse_id": str(nurse.id), "month": MONTH},
    )
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")


# ================================================================ billing
def test_billing_generate_finalize_pay_pdf(client):
    csrf = _auth(client)
    _, patient = _make_patient()

    # items ₹: 2 × ₹50 = ₹100 subtotal; discount ₹1; tax ₹0.50
    r = client.post(
        "/admin/billing/generate",
        data={
            "_csrf": csrf, "patient_id": str(patient.id),
            "period_from": "2026-01-01", "period_to": "2026-01-31",
            "mode": "items",
            "item1_desc": "Room charge", "item1_qty": "2", "item1_rate": "50",
            "discount": "1", "tax": "0.5",
        },
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    bill = PatientBill.objects.first()
    assert bill is not None
    assert bill.status == "DRAFT"
    assert bill.subtotal == 10000              # 2 × 5000 paise
    assert bill.total == 10000 - 100 + 50      # 9950 paise
    assert AdminAuditLog.objects(action="generate", module="billing").count() == 1

    # list page + filter
    page = client.get("/admin/billing")
    assert bill.bill_no in page.text
    drafts = client.get("/admin/billing", params={"status": "DRAFT"})
    assert bill.bill_no in drafts.text
    unpaid = client.get("/admin/billing", params={"status": "UNPAID"})
    assert bill.bill_no not in unpaid.text

    # finalize -> UNPAID + audit
    r2 = client.post(
        f"/admin/billing/{bill.id}/finalize",
        data={"_csrf": csrf}, follow_redirects=False,
    )
    assert r2.status_code == 302, r2.text
    bill.reload()
    assert bill.status == "UNPAID"
    assert AdminAuditLog.objects(action="finalize", module="billing").count() == 1

    # mark paid manual cash -> PAID + MANUAL history row + audit
    r3 = client.post(
        f"/admin/billing/{bill.id}/mark-paid",
        data={"_csrf": csrf, "mode": "cash", "reference": "CASH-1"},
        follow_redirects=False,
    )
    assert r3.status_code == 302, r3.text
    bill.reload()
    assert bill.status == "PAID"
    hist = AllPaymentsHistory.objects(purpose="BILL").first()
    assert hist is not None and hist.razorpay_payment_id.startswith("MANUAL-")
    assert AdminAuditLog.objects(action="mark_paid", module="billing").count() == 1

    # dobara mark-paid -> 409
    assert client.post(
        f"/admin/billing/{bill.id}/mark-paid",
        data={"_csrf": csrf, "mode": "cash"}, follow_redirects=False,
    ).status_code == 409

    # PDF download
    r4 = client.get(f"/admin/billing/{bill.id}/pdf")
    assert r4.status_code == 200
    assert r4.content.startswith(b"%PDF")


def test_billing_duty_mode_and_validation(client):
    csrf = _auth(client)
    _, patient = _make_patient(phone="8866111122", name="Duty Patient")
    # items na duty -> 400
    r = client.post(
        "/admin/billing/generate",
        data={
            "_csrf": csrf, "patient_id": str(patient.id),
            "period_from": "2026-01-01", "period_to": "2026-01-31",
            "mode": "items",
        },
        follow_redirects=False,
    )
    assert r.status_code == 400

    # duty mode bina attendance/duty ke -> service400 (Phase-4 rule)
    r2 = client.post(
        "/admin/billing/generate",
        data={
            "_csrf": csrf, "patient_id": str(patient.id),
            "period_from": "2026-01-01", "period_to": "2026-01-31",
            "mode": "duty",
        },
        follow_redirects=False,
    )
    assert r2.status_code == 400


# ================================================================ payments
def test_payments_history_filters_and_pagination(client):
    csrf = _auth(client)
    u = User(role=Role.NURSE, phone="9866222222", name="Pay User").save()
    for i in range(30):
        AllPaymentsHistory(
            user=u, purpose="JOINING" if i % 2 == 0 else "BILL",
            amount=5000, status="PAID" if i % 3 == 0 else "CREATED",
            razorpay_order_id=f"order_{i}",
            razorpay_payment_id=f"pay_{i}",
        ).save()

    page = client.get("/admin/payments")
    assert page.status_code == 200
    assert page.text.count('order_') <= 25 + 5   # page rows bounded (25)

    # NOTE: exact cell match — "order_1" order_16 ka substring hota hai!
    r = client.get("/admin/payments", params={"purpose": "JOINING"})
    assert ">order_0<" in r.text and ">order_1<" not in r.text  # even = JOINING

    r2 = client.get("/admin/payments", params={"status": "PAID"})
    assert ">order_0<" in r2.text and ">order_1<" not in r2.text  # i%3==0 = PAID

    r3 = client.get("/admin/payments", params={"q": "9866222222"})
    assert "Pay User" in r3.text


def test_joining_fee_setting(client):
    csrf = _auth(client)
    r = client.post(
        "/admin/payments/joining-fee",
        data={"_csrf": csrf, "amount_rupees": "75"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    site = get_site_settings()
    assert site.joining_fee_amount == 7500        # ₹75 -> PAISE
    assert AdminAuditLog.objects(action="update", module="payments").count() == 1

    # public endpoint ab wahi dikhata hai (client-side amount rule intact)
    pub = client.get("/settings/public")
    assert pub.json()["joining_fee_amount"] == 7500

    # invalid amount -> 400
    r2 = client.post(
        "/admin/payments/joining-fee",
        data={"_csrf": csrf, "amount_rupees": "abc"},
        follow_redirects=False,
    )
    assert r2.status_code == 400


# ================================================================ permissions
def test_finance_modules_403(client, make_user):
    make_user(
        Role.ADMIN, "9777777744", password="Sal@Perm1",
        name="Salary Only", admin_permissions=["salary"],
    )
    _auth(client, "9777777744", "Sal@Perm1")
    for path in ("/admin/billing", "/admin/payments"):
        r = client.get(path, headers={"Accept": "text/html"},
                       follow_redirects=False)
        assert r.status_code == 403, path
        assert "Access Denied" in r.text
    assert client.get("/admin/salary").status_code == 200
