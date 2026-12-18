"""Phase 4 — billing: items/duty-days generate, bill_no counter (unique),
draft edit, finalize, manual mark-paid, scoping (patient own / admin), PDF."""
import re
from datetime import date

from app.models.money import AllPaymentsHistory, PatientBill
from app.models.nurse import NurseAttendance
from app.services.nurse_service import utcnow

ADMIN = ("9000000001", "Admin@12345")
MONTH = utcnow().strftime("%Y%m")


def _gen_items(client, h, patient_id, **extra):
    payload = {
        "patient_id": patient_id,
        "period_from": "2026-01-01",
        "period_to": "2026-01-31",
        "items": [
            {"description": "Room charge", "qty": 2, "rate": 50000},
            {"description": "Medicine", "qty": 1.5, "rate": 2000},
        ],
        "discount": 1000,
        "tax": 500,
    }
    payload.update(extra)
    return client.post("/billing/generate", json=payload, headers=h)


def test_generate_from_items_totals_and_bill_no(client, api_login, make_patient):
    _, patient = make_patient()
    h = api_login(*ADMIN)
    r = _gen_items(client, h, str(patient.id))
    assert r.status_code == 201, r.text
    bill = r.json()["bill"]
    # subtotal = 2*50000 + 1.5*2000 = 103000 ; total = 103000 - 1000 + 500
    assert bill["subtotal"] == 103000
    assert bill["total"] == 102500
    assert bill["status"] == "DRAFT"
    assert re.fullmatch(rf"WC-{MONTH}-\d{{4}}", bill["bill_no"])


def test_bill_no_unique_under_repeated_generation(client, api_login, make_patient):
    _, patient = make_patient()
    h = api_login(*ADMIN)
    b1 = _gen_items(client, h, str(patient.id)).json()["bill"]["bill_no"]
    b2 = _gen_items(client, h, str(patient.id)).json()["bill"]["bill_no"]
    assert b1 != b2  # counter — count()+1 race nahi
    assert PatientBill.objects().count() == 2


def test_generate_from_duty_days(client, api_login, make_nurse, make_patient):
    """Duty-days bill: assigned nurse ki attendance (period) x price_perday."""
    nurse_user, _ = make_nurse()
    _, patient = make_patient()

    # duty @ ₹400/day (40000 paise) + 2 present days in period
    duty_defaults = dict(
        duty_type="10HR", shift="DAY", care_role="NURSING", ward="W1",
        room_no="101", price_perday=40000, duration_days=30, is_active=True,
        duty_start=utcnow(),
    )
    from app.models.nurse import NurseDuty

    NurseDuty(nurse=nurse_user, patient=patient, **duty_defaults).save()
    for d in (date(2026, 1, 10), date(2026, 1, 12)):
        NurseAttendance(
            nurse=nurse_user, date=d, punch_in_at=utcnow(), method="FACE"
        ).save()

    h = api_login(*ADMIN)
    r = _gen_items(
        client, h, str(patient.id),
        items=[], from_duty=True,
        period_from="2026-01-01", period_to="2026-01-31",
    )
    assert r.status_code == 201, r.text
    bill = r.json()["bill"]
    assert bill["subtotal"] == 80000          # 2 days x 40000
    assert bill["total"] == 80000 - 1000 + 500
    assert bill["items"][0]["qty"] == 2
    assert "Nursing care" in bill["items"][0]["description"]


def test_generate_requires_items_or_duty(client, api_login, make_patient):
    _, patient = make_patient()
    h = api_login(*ADMIN)
    r = client.post(
        "/billing/generate",
        json={"patient_id": str(patient.id),
              "period_from": "2026-01-01", "period_to": "2026-01-31"},
        headers=h,
    )
    assert r.status_code == 422


def test_edit_draft_only_then_finalize(client, api_login, make_patient):
    _, patient = make_patient()
    h = api_login(*ADMIN)
    bill = _gen_items(client, h, str(patient.id)).json()["bill"]

    # edit while DRAFT -> total recompute (103000 - 5000 + 500)
    r = client.put(
        f"/billing/{bill['id']}", json={"discount": 5000}, headers=h
    )
    assert r.status_code == 200
    assert r.json()["bill"]["total"] == 98500

    assert client.post(f"/billing/{bill['id']}/finalize", headers=h).status_code == 200
    assert client.get(f"/billing/{bill['id']}", headers=h).json()["bill"]["status"] == "UNPAID"

    # finalized -> edit 409, double finalize 409
    assert client.put(
        f"/billing/{bill['id']}", json={"discount": 1}, headers=h
    ).status_code == 409
    assert client.post(f"/billing/{bill['id']}/finalize", headers=h).status_code == 409


def test_mark_paid_manual_cash_upi(client, api_login, make_patient):
    _, patient = make_patient()
    h = api_login(*ADMIN)
    bill = _gen_items(client, h, str(patient.id)).json()["bill"]

    # DRAFT par mark-paid -> 409
    r0 = client.post(
        f"/billing/{bill['id']}/mark-paid",
        json={"mode": "cash", "reference": "X1"}, headers=h,
    )
    assert r0.status_code == 409

    client.post(f"/billing/{bill['id']}/finalize", headers=h)
    r = client.post(
        f"/billing/{bill['id']}/mark-paid",
        json={"mode": "upi", "reference": "UPI-9988"}, headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["bill"]["status"] == "PAID"

    # history: MANUAL-* payment row (purpose BILL)
    hist = AllPaymentsHistory.objects(purpose="BILL").first()
    assert hist is not None
    assert hist.razorpay_payment_id.startswith("MANUAL-")
    assert hist.status == "PAID"

    # dobara mark-paid -> 409
    r2 = client.post(
        f"/billing/{bill['id']}/mark-paid",
        json={"mode": "cash"}, headers=h,
    )
    assert r2.status_code == 409


def test_patient_bills_scoped_own_only(client, api_login, make_patient):
    p1u, p1 = make_patient()
    p2u, p2 = make_patient(phone="8888888877", name="Patient Two")
    h = api_login(*ADMIN)
    b1 = _gen_items(client, h, str(p1.id)).json()["bill"]
    b2 = _gen_items(client, h, str(p2.id)).json()["bill"]

    hp1 = api_login("8888888888", "Patient@123")
    hp2 = api_login("8888888877", "Patient@123")

    # list: sirf apna
    mine = client.get("/billing/my", headers=hp1).json()["bills"]
    assert len(mine) == 1 and mine[0]["id"] == b1["id"]

    # detail: apna 200, doosre ka 404
    assert client.get(f"/billing/{b1['id']}", headers=hp1).status_code == 200
    assert client.get(f"/billing/{b2['id']}", headers=hp1).status_code == 404
    assert client.get(f"/billing/{b1['id']}", headers=hp2).status_code == 404


def test_nurse_cannot_touch_bills(client, api_login, make_nurse, make_patient):
    _, patient = make_patient()
    h = api_login(*ADMIN)
    bill = _gen_items(client, h, str(patient.id)).json()["bill"]
    make_nurse()
    hn = api_login("9999999999", "Nurse@1234")
    # nurse ke paas billing permission nahi -> 403 (sirf apne bills nahi — koi bhi)
    assert client.get(f"/billing/{bill['id']}", headers=hn).status_code == 403
    assert client.get(f"/billing/{bill['id']}/pdf", headers=hn).status_code == 403
    assert client.get("/billing/list", headers=hn).status_code == 403
    assert client.post(
        "/billing/generate",
        json={"patient_id": str(patient.id),
              "period_from": "2026-01-01", "period_to": "2026-01-31",
              "items": [{"description": "x", "qty": 1, "rate": 100}]},
        headers=hn,
    ).status_code == 403


def test_bill_pdf_patient_own(client, api_login, make_patient):
    p1u, p1 = make_patient()
    p2u, p2 = make_patient(phone="8888888877", name="Patient Two")
    h = api_login(*ADMIN)
    b1 = _gen_items(client, h, str(p1.id)).json()["bill"]
    b2 = _gen_items(client, h, str(p2.id)).json()["bill"]

    hp1 = api_login("8888888888", "Patient@123")
    hp2 = api_login("8888888877", "Patient@123")

    r = client.get(f"/billing/{b1['id']}/pdf", headers=hp1)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")

    # doosre patient ki bill download -> 404
    assert client.get(f"/billing/{b2['id']}/pdf", headers=hp1).status_code == 404
    assert client.get(f"/billing/{b1['id']}/pdf", headers=hp2).status_code == 404


def test_admin_list_filter_by_status(client, api_login, make_patient):
    _, patient = make_patient()
    h = api_login(*ADMIN)
    b1 = _gen_items(client, h, str(patient.id)).json()["bill"]
    b2 = _gen_items(client, h, str(patient.id)).json()["bill"]
    client.post(f"/billing/{b2['id']}/finalize", headers=h)

    drafts = client.get("/billing/list", params={"status": "DRAFT"}, headers=h).json()["bills"]
    assert [b["id"] for b in drafts] == [b1["id"]]
    unpaid = client.get("/billing/list", params={"status": "UNPAID"}, headers=h).json()["bills"]
    assert [b["id"] for b in unpaid] == [b2["id"]]
