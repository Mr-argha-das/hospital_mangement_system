"""Phase 5 group (f) — hospital, About/Terms sanitizer, site settings,
audit viewer, consent verify+PDF, SOS ack/resolve+note, complaints status,
leads CRUD+hard delete, equipment, medicine hard delete, notifications
broadcast+history, visits complete, module 403s."""
import re

from app.models.audit import AdminAuditLog
from app.models.nurse import NurseConsent, NurseProfile
from app.models.ops import Complaint, Medicine, Notification, SOSAlert
from app.models.settings import get_site_settings
from app.models.user import HospitalModel, Role, User

ADMIN = ("9000000001", "Admin@12345")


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


# ================================================================ hospital
def test_hospital_crud_and_toggle(client):
    csrf = _auth(client)
    r = client.post(
        "/admin/hospital/create",
        data={"_csrf": csrf, "name": "WeCare Jaipur", "address": "Vaishali Nagar",
              "phone": "9829000001", "email": "jpr@example.com"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    h = HospitalModel.objects(name="WeCare Jaipur").first()
    assert h is not None and h.is_active
    assert AdminAuditLog.objects(action="create", module="hospital").count() == 1

    page = client.get("/admin/hospital")
    assert "WeCare Jaipur" in page.text and "Edit" in page.text

    client.post(f"/admin/hospital/{h.id}/update",
                data={"_csrf": csrf, "name": "WeCare Jaipur HQ"},
                follow_redirects=False)
    h.reload()
    assert h.name == "WeCare Jaipur HQ"

    client.post(f"/admin/hospital/{h.id}/toggle",
                data={"_csrf": csrf}, follow_redirects=False)
    h.reload()
    assert h.is_active is False
    assert AdminAuditLog.objects(action="deactivate", module="hospital").count() == 1


# ================================================================ about + sanitizer
def test_about_sanitizer_strips_script_and_onerror(client):
    csrf = _auth(client)
    evil = ('<h2>About Us</h2><p onclick="steal()">Hi '
            '<script>alert(1)</script><img src=x onerror=alert(2)></p>'
            '<a href="javascript:alert(3)">bad</a>'
            '<a href="https://wecare.example">good</a>')
    from io import BytesIO
    from PIL import Image

    image_buffer = BytesIO()
    Image.new("RGB", (8, 8), (20, 120, 130)).save(image_buffer, format="PNG")
    r = client.post(
        "/admin/about/save",
        data={"_csrf": csrf, "about": evil, "terms": "<p>T</p>",
              "nurse_consent_terms_html": '<h2 class="align-center">Nurse terms</h2>'
              '<p><font size="5">Larger text</font> <strong>Important</strong></p>',
              "privacy": "<p>P</p>", "about_heading": "Meet the team",
              "about_description": "Care rooted in compassion."},
        files={"about_image": ("about.png", image_buffer.getvalue(), "image/png")},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    site = get_site_settings()
    saved = site.about_html
    # mandated: <script> + onerror= strip, allowlisted tag + https link rehta hai
    assert "<script" not in saved and "alert(1)" not in saved
    assert "onerror=" not in saved and "onclick" not in saved
    assert "javascript:" not in saved
    assert "<h2>About Us</h2>" in saved
    assert 'href="https://wecare.example"' in saved
    assert AdminAuditLog.objects(action="update", module="about").count() == 1
    assert site.about_heading == "Meet the team"
    assert site.about_description == "Care rooted in compassion."
    assert site.about_image_path.startswith("/uploads/brand/")
    assert '<h2 class="align-center">Nurse terms</h2>' in site.nurse_consent_terms_html
    assert '<font size="5">Larger text</font>' in site.nurse_consent_terms_html
    public = client.get("/settings/public").json()
    assert public["about_heading"] == "Meet the team"
    assert public["about_description"] == "Care rooted in compassion."
    assert public["about_image_path"] == site.about_image_path

    # page render bhi sanitized dikhata hai (autoescape + no script)
    page = client.get("/admin/about")
    assert page.status_code == 200
    assert "<script>alert" not in page.text


def test_html_sanitize_unit():
    from app.services.html_sanitize import sanitize_html

    out = sanitize_html(
        '<div class="x"><b>b</b><iframe src="evil"></iframe>'
        '<p>keep <em>i</em></p><a href="javascript:x">j</a></div>'
    )
    assert "<iframe" not in out and "evil" not in out
    assert "<b>b</b>" in out and "<em>i</em>" in out
    assert 'href="javascript' not in out
    assert sanitize_html(None) == "" and sanitize_html("") == ""
    # <form> = DROP_CONTENT (auto-submit form attack) — tag + content dono
    assert sanitize_html("<form>hello</form>") == ""
    # Admin-configured terms keep the limited rich formatting, but font sizes are bounded.
    formatted = sanitize_html(
        '<h2 class="align-center">Title</h2>'
        '<font size="5">Large</font><font size="9">Safe but default size</font>'
    )
    assert '<h2 class="align-center">Title</h2>' in formatted
    assert '<font size="5">Large</font>' in formatted
    assert '<font size="9"' not in formatted
    # unknown NON-dropped tag drop but text keep
    assert "hello" in sanitize_html("<blink>hello</blink>")


# ================================================================ site settings
def test_site_settings_save(client):
    csrf = _auth(client)
    r = client.post(
        "/admin/settings/save",
        data={"_csrf": csrf, "company_name": "WeCare Care Pvt Ltd",
              "company_address": "Jaipur RJ", "company_phone": "9829000002",
              "company_email": "care@example.com"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    site = get_site_settings()
    assert site.company_name == "WeCare Care Pvt Ltd"
    assert AdminAuditLog.objects(action="update", module="settings").count() == 1
    page = client.get("/admin/settings")
    assert "WeCare Care Pvt Ltd" in page.text


def test_logo_upload_is_exposed_in_public_settings(client):
    from io import BytesIO
    from PIL import Image

    csrf = _auth(client)
    image = Image.new("RGB", (8, 8), (20, 120, 130))
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    response = client.post(
        "/admin/settings/save",
        data={"_csrf": csrf, "company_name": "Jaipur Care"},
        files={"logo": ("brand.png", buffer.getvalue(), "image/png")},
        follow_redirects=False,
    )
    assert response.status_code == 302, response.text
    public = client.get("/settings/public")
    assert public.status_code == 200
    body = public.json()
    assert body["company_name"] == "Jaipur Care"
    assert body["logo_url"].startswith("/uploads/brand/")
    assert body["about_html"] == "" and "terms_html" in body and "privacy_html" in body
    assert "nurse_consent_terms_html" in body
    uploaded = client.get(body["logo_url"])
    assert uploaded.status_code == 200 and uploaded.headers["content-type"] == "image/png"


# ================================================================ audit viewer
def test_audit_viewer_filters(client):
    csrf = _auth(client)
    client.post(
        "/admin/hospital/create",
        data={"_csrf": csrf, "name": "Audit Hosp"}, follow_redirects=False,
    )
    page = client.get("/admin/settings/audit")
    assert page.status_code == 200
    assert "Audit Hosp" in page.text          # summary row visible
    only_hospital = client.get("/admin/settings/audit", params={"module": "hospital"})
    assert "Audit Hosp" in only_hospital.text
    only_login = client.get("/admin/settings/audit", params={"module": "login"})
    assert "Audit Hosp" not in only_login.text
    q_hit = client.get("/admin/settings/audit", params={"q": "Audit Hosp"})
    assert "Audit Hosp" in q_hit.text


# ================================================================ consent
def test_consent_verify_and_pdf(client):
    csrf = _auth(client)
    nurse = User(role=Role.NURSE, phone="9877000001", name="C Nurse").save()
    NurseProfile(user=nurse, verification_status="APPROVED").save()
    c = NurseConsent(
        nurse=nurse, shift_type="DAY", duty_hours=8, salary=2000000,
        payment_mode="UPI", accepted_terms=True, accepted_duty=True,
        accepted_payment=True, signed_at=None,
        admin_verified=False,
    ).save()

    # unsigned verify -> 400
    r = client.post(f"/admin/consent/{c.id}/verify",
                    data={"_csrf": csrf}, follow_redirects=False)
    assert r.status_code == 400

    # sign karo (direct) -> verify OK + audit
    from app.services.nurse_service import utcnow

    c.signed_at = utcnow()
    c.save()
    r2 = client.post(f"/admin/consent/{c.id}/verify",
                     data={"_csrf": csrf}, follow_redirects=False)
    assert r2.status_code == 302, r2.text
    c.reload()
    assert c.admin_verified is True
    assert AdminAuditLog.objects(action="verify", module="consent").count() == 1

    # PDF: bina file ke 404
    assert client.get(f"/admin/consent/{c.id}/pdf").status_code == 404

    # file seed karo (nurse_service wahi path use karta hai) -> 200 %PDF
    from pathlib import Path

    app_root = Path(__file__).resolve().parents[1] / "app"
    out = app_root / "uploads" / "consents"
    out.mkdir(parents=True, exist_ok=True)
    fname = f"test_{c.id}.pdf"
    (out / fname).write_bytes(b"%PDF-1.4 test")
    c.pdf_path = f"uploads/consents/{fname}"
    c.save()
    r3 = client.get(f"/admin/consent/{c.id}/pdf")
    assert r3.status_code == 200 and r3.content.startswith(b"%PDF")

    # traversal guard: pdf_path uploads se bahar -> 404
    c.pdf_path = "kyc/../../secret.txt"
    c.save()
    assert client.get(f"/admin/consent/{c.id}/pdf").status_code == 404


# ================================================================ sos
def test_sos_acknowledge_and_resolve_with_note(client):
    csrf = _auth(client)
    u = User(role=Role.PATIENT, phone="8877000001", name="SOS User").save()
    alert = SOSAlert(user=u, latitude=26.91, longitude=75.82,
                     message="fall!", status="OPEN").save()

    # resolve without ack -> 409 (Phase-4 rule)
    r = client.post(f"/admin/sos/{alert.id}/resolve",
                    data={"_csrf": csrf, "note": "x"}, follow_redirects=False)
    assert r.status_code == 409

    # blank note -> wapas form (flash error), state unchanged
    client.post(f"/admin/sos/{alert.id}/acknowledge",
                data={"_csrf": csrf}, follow_redirects=False)
    r0 = client.post(f"/admin/sos/{alert.id}/resolve",
                     data={"_csrf": csrf, "note": "  "},
                     follow_redirects=False)
    assert r0.status_code == 302 and "resolve_id" in r0.headers["location"]
    alert.reload()
    assert alert.status == "ACKNOWLEDGED"

    # resolve with note -> RESOLVED + note stored + audit
    r2 = client.post(f"/admin/sos/{alert.id}/resolve",
                     data={"_csrf": csrf, "note": "Daughter informed"},
                     follow_redirects=False)
    assert r2.status_code == 302, r2.text
    alert.reload()
    assert alert.status == "RESOLVED"
    assert alert.resolution_note == "Daughter informed"
    assert AdminAuditLog.objects(action="resolve", module="sos").count() == 1

    # page: map link + auto-refresh
    page = client.get("/admin/sos")
    assert "openstreetmap.org" in page.text
    assert 'content="30"' in page.text


# ================================================================ complaints
def test_complaint_status_workflow(client):
    csrf = _auth(client)
    u = User(role=Role.PATIENT, phone="8877000002", name="Complainer").save()
    c = Complaint(filed_by=u, subject="Noise at night",
                  description="ward 3", status="OPEN").save()
    page = client.get("/admin/complaints")
    assert "Noise at night" in page.text

    # OPEN -> IN_PROGRESS (hidden status field form)
    r = client.post(
        f"/admin/complaints/{c.id}/status",
        data={"_csrf": csrf, "status": "IN_PROGRESS"}, follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    c.reload()
    assert c.status == "IN_PROGRESS"

    # invalid status -> 400
    r2 = client.post(f"/admin/complaints/{c.id}/status",
                     data={"_csrf": csrf, "status": "WAT"},
                     follow_redirects=False)
    assert r2.status_code == 400

    # edit subject
    client.post(f"/admin/complaints/{c.id}/update",
                data={"_csrf": csrf, "subject": "Noise fixed",
                      "description": "done"}, follow_redirects=False)
    c.reload()
    assert c.subject == "Noise fixed"
    # koi delete route nahi (spec: complaints = no hard delete)
    assert client.delete(f"/admin/complaints/{c.id}").status_code in (404, 405)


# ================================================================ leads
def test_lead_crud_and_hard_delete(client):
    csrf = _auth(client)
    r = client.post(
        "/admin/leads/create",
        data={"_csrf": csrf, "name": "Ravi Sharma", "phone": "7877000001",
              "source": "web", "status": "NEW", "notes": "called once"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    from app.models.ops import Lead

    lead = Lead.objects(phone="7877000001").first()
    assert lead is not None and lead.status == "NEW"
    assert AdminAuditLog.objects(action="create", module="leads").count() == 1

    client.post(f"/admin/leads/{lead.id}/update",
                data={"_csrf": csrf, "name": "Ravi S", "phone": "7877000001",
                      "source": "referral", "status": "CONTACTED",
                      "notes": "interested"},
                follow_redirects=False)
    lead.reload()
    assert lead.status == "CONTACTED" and lead.source == "referral"

    # HARD delete (spec allows) + audit
    r2 = client.post(f"/admin/leads/{lead.id}/delete",
                     data={"_csrf": csrf}, follow_redirects=False)
    assert r2.status_code == 302
    assert Lead.objects(id=lead.id).count() == 0
    assert AdminAuditLog.objects(action="delete", module="leads").count() == 1


# ================================================================ equipment
def test_equipment_crud_status_no_delete(client):
    csrf = _auth(client)
    r = client.post(
        "/admin/equipment/create",
        data={"_csrf": csrf, "name": "Ventilator 1", "category": "vent",
              "asset_tag": "EQ-001", "status": "AVAILABLE", "location": "ICU"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    from app.models.ops import Equipment

    e = Equipment.objects(asset_tag="EQ-001").first()
    assert e is not None and e.status == "AVAILABLE"

    client.post(f"/admin/equipment/{e.id}/update",
                data={"_csrf": csrf, "name": "Ventilator 1",
                      "status": "IN_USE", "location": "Ward 2",
                      "category": "vent", "asset_tag": "EQ-001"},
                follow_redirects=False)
    e.reload()
    assert e.status == "IN_USE"
    assert AdminAuditLog.objects(action="update", module="equipment").count() == 1
    # hard delete nahi (spec)
    assert client.delete(f"/admin/equipment/{e.id}").status_code in (404, 405)


def test_equipment_assignment_and_return_history(client, make_patient):
    csrf = _auth(client)
    from app.models.ops import Equipment, EquipmentAssignment

    patient_user, patient = make_patient(phone="8899000001", name="Equipment patient")
    equipment = Equipment(name="Oxygen concentrator", asset_tag="EQ-ASSIGN-1").save()
    setup_url = f"/admin/patients/{patient_user.id}/setup"
    setup_page = client.get(setup_url)
    assert setup_page.status_code == 200 and "Assign equipment" in setup_page.text
    page = client.get("/admin/equipment/assignments")
    assert page.status_code == 200 and "Assign equipment" in page.text

    assigned = client.post(
        "/admin/equipment/assign",
        data={
            "_csrf": csrf, "equipment_id": str(equipment.id), "patient_id": str(patient.id),
            "rate": "12.50", "billing_basis": "DAY",
            "start_date": "2026-01-01", "end_date": "2026-01-03",
            "return_to": setup_url,
        },
        follow_redirects=False,
    )
    assert assigned.status_code == 302, assigned.text
    assert assigned.headers["location"] == setup_url
    refreshed_setup = client.get(setup_url)
    assert "Equipment assigned" in refreshed_setup.text
    equipment.reload()
    assert equipment.status == "IN_USE"
    record = EquipmentAssignment.objects(equipment=equipment, patient=patient).first()
    assert record is not None and record.returned_at is None
    assert record.rate_paise == 1250
    assert record.billing_basis == "DAY"
    assert record.start_date.isoformat() == "2026-01-01"
    assert record.end_date.isoformat() == "2026-01-03"
    assert record.total_amount_paise == 3750
    history_page = client.get(f"/admin/equipment/assignments?patient_id={patient.id}")
    assert history_page.status_code == 200 and "₹37.50" in history_page.text
    patient_page = client.get(f"/admin/patients/{patient.user.id}")
    assert patient_page.status_code == 200
    assert "₹12.50 / day" in patient_page.text and "₹37.50" in patient_page.text

    returned = client.post(
        f"/admin/equipment/assignments/{record.id}/return?patient_id={patient.id}",
        data={"_csrf": csrf}, follow_redirects=False,
    )
    assert returned.status_code == 302, returned.text
    record.reload()
    equipment.reload()
    assert record.returned_at is not None and equipment.status == "AVAILABLE"


def test_equipment_monthly_charge_prorates_partial_calendar_months():
    from datetime import date

    from app.services.panel_ops_service import equipment_total_paise

    # ₹3,100 monthly: Jan 17–31 (15/31) + all of February.
    assert equipment_total_paise(310000, date(2025, 1, 17), date(2025, 2, 28), "MONTH") == 460000
    assert equipment_total_paise(10000, date(2025, 1, 1), date(2025, 1, 3), "DAY") == 30000


# ================================================================ medicine
def test_medicine_crud_and_hard_delete(client):
    csrf = _auth(client)
    r = client.post(
        "/admin/medicine/create",
        data={"_csrf": csrf, "name": "Paracetamol 500", "generic_name": "PCM",
              "form": "tablet", "strength": "500mg",
              "manufacturer": "XYZ Pharma"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    m = Medicine.objects(name="Paracetamol 500").first()
    assert m is not None and m.is_active
    assert AdminAuditLog.objects(action="create", module="medicine").count() == 1

    client.post(f"/admin/medicine/{m.id}/update",
                data={"_csrf": csrf, "name": "Paracetamol 650",
                      "generic_name": "PCM", "form": "tablet",
                      "strength": "650mg", "manufacturer": "XYZ Pharma"},
                follow_redirects=False)
    m.reload()
    assert m.strength == "650mg"

    # HARD delete (spec) + audit
    r2 = client.post(f"/admin/medicine/{m.id}/delete",
                     data={"_csrf": csrf}, follow_redirects=False)
    assert r2.status_code == 302
    assert Medicine.objects(id=m.id).count() == 0
    assert AdminAuditLog.objects(action="delete", module="medicine").count() == 1


# ================================================================ notifications
def test_notification_broadcast_and_history(client, monkeypatch):
    from app.services import fcm_service

    monkeypatch.setattr(fcm_service, "send_to_tokens",
                        lambda *a, **k: [])
    csrf = _auth(client)
    User(role=Role.NURSE, phone="9877000002", name="N1").save()
    User(role=Role.PATIENT, phone="8877000003", name="P1").save()

    r = client.post(
        "/admin/notifications/broadcast",
        data={"_csrf": csrf, "title": "Ward meeting", "body": "5 PM today",
              "target": "role", "role": "NURSE", "phone": ""},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.text
    assert Notification.objects(title="Ward meeting").count() == 1   # sirf NURSE
    assert AdminAuditLog.objects(action="broadcast",
                                 module="notifications").count() == 1

    # all users target
    client.post(
        "/admin/notifications/broadcast",
        data={"_csrf": csrf, "title": "All hands", "body": "notice",
              "target": "all", "role": "", "phone": ""},
        follow_redirects=False,
    )
    assert Notification.objects(title="All hands").count() >= 2

    # user target — galat phone -> 404
    bad = client.post(
        "/admin/notifications/broadcast",
        data={"_csrf": csrf, "title": "x", "body": "y",
              "target": "user", "phone": "1111111111"},
        follow_redirects=False,
    )
    assert bad.status_code == 404

    page = client.get("/admin/notifications")
    assert "Ward meeting" in page.text and "All hands" in page.text


# ================================================================ visits
def test_visits_list_and_complete(client):
    csrf = _auth(client)
    from app.models.doctor import DoctorProfile, DoctorVisit
    from app.models.patient import PatientProfile

    doc = User(role=Role.DOCTOR, phone="7877000002", name="Dr V").save()
    DoctorProfile(user=doc, specialization="MD").save()
    pat = PatientProfile(
        user=User(role=Role.PATIENT, phone="8877000004", name="VP").save(),
        name="Visit Patient", age=50, gender="MALE",
    ).save()
    v = DoctorVisit(doctor=doc, patient=pat, status="ACTIVE").save()

    page = client.get("/admin/visits")
    assert "Visit Patient" in page.text and "ACTIVE" in page.text

    r = client.post(f"/admin/visits/{v.id}/complete",
                    data={"_csrf": csrf}, follow_redirects=False)
    assert r.status_code == 302, r.text
    v.reload()
    assert v.status == "COMPLETED" and v.completed_at is not None
    assert AdminAuditLog.objects(action="complete", module="visits").count() == 1

    # dobara complete -> 409
    assert client.post(f"/admin/visits/{v.id}/complete",
                       data={"_csrf": csrf},
                       follow_redirects=False).status_code == 409

    # filter completed
    done = client.get("/admin/visits", params={"status": "COMPLETED"})
    assert "Visit Patient" in done.text


# ================================================================ permissions
def test_misc_modules_403(client, make_user):
    make_user(
        Role.ADMIN, "9777777733", password="Med@Perm1",
        name="Med Admin", admin_permissions=["medicine"],
    )
    _auth(client, "9777777733", "Med@Perm1")
    for path in ("/admin/complaints", "/admin/leads", "/admin/equipment",
                 "/admin/sos", "/admin/about", "/admin/settings",
                 "/admin/consent", "/admin/notifications", "/admin/visits",
                 "/admin/hospital", "/admin/exports"):
        r = client.get(path, headers={"Accept": "text/html"},
                       follow_redirects=False)
        assert r.status_code == 403, path
        assert "Access Denied" in r.text
    assert client.get("/admin/medicine").status_code == 200
    # exports endpoint bhi module exports se guard hota hai
    r = client.get("/admin/export/excel?kind=nurses",
                   headers={"Accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 403
