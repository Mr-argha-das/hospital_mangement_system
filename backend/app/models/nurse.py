"""Nurse domain documents: NurseProfile, NurseDuty, NurseVisit,
NurseLiveLocation, NurseConsent, NurseSalary."""
from datetime import datetime, timezone

from mongoengine import (
    BooleanField,
    DateField,
    DateTimeField,
    Document,
    EmbeddedDocument,
    EmbeddedDocumentField,
    FloatField,
    IntField,
    ListField,
    ReferenceField,
    StringField,
)

from app.models.import_fields import LegacyImport

from app.models.user import User

# --- allowed values (prompt diye gaye hain) ---
VERIFICATION_STATUSES = ["PENDING", "APPROVED", "REJECTED"]
DUTY_TYPES = ["10HR", "12HR", "24HR", "FLEX"]
SHIFTS = ["DAY", "NIGHT", "24_HOURS"]
CARE_ROLES = ["NURSING", "CARETAKER", "BABY_CARETAKER", "OTHER"]


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class BankDetails(EmbeddedDocument):
    account_holder_name = StringField()
    bank_name = StringField()
    branch_name = StringField()
    account_number = StringField()
    ifsc_code = StringField()
    upi_id = StringField()


class NurseProfile(LegacyImport):
    """Nurse ka extended profile — self-signup se banta hai, admin APPROVED karta hai.

    Bank details sirf detail-view mein jaati hain (masked), list endpoints mein kabhi nahi.
    Aadhaar number DB mein full store hota hai, API response mein hamesha masked (last 4).
    """

    user = ReferenceField(User, required=True, unique=True)
    nurse_type = StringField()  # values prompt mein specified nahi (open question)
    gender = StringField(max_length=20)
    permanent_address = StringField(max_length=500)
    alternative_address = StringField(max_length=500)

    aadhaar_front = StringField()
    aadhaar_back = StringField()
    aadhaar_number = StringField()
    aadhaar_verified = BooleanField(default=False)

    qualification_docs = ListField(StringField(), default=list)
    experience_docs = ListField(StringField(), default=list)
    medical_docs = ListField(StringField(), default=list)
    police_docs = ListField(StringField(), default=list)

    profile_photo = StringField()
    digital_signature = StringField()
    digital_signature_verify = BooleanField(default=False)

    verification_status = StringField(default="PENDING", choices=VERIFICATION_STATUSES)
    police_verification_status = StringField(default="PENDING")

    bank = EmbeddedDocumentField(BankDetails, null=True)

    created_by = StringField(default="ADMIN")
    created_at = DateTimeField(default=utcnow)
    updated_at = DateTimeField(default=utcnow)

    meta = {
        "collection": "nurse_profiles",
        "indexes": [
            {"fields": ["user"], "unique": True},
            # Phase 5 panel: approval queue / status filters
            {"fields": ["verification_status"]},
        ],
    }


class NurseDuty(LegacyImport):
    """Patient par assigned duty — check-in/out isi par lagta hai."""

    nurse = ReferenceField(User, required=True)
    patient = ReferenceField("PatientProfile", required=True)  # patient.py mein defined
    duty_type = StringField(choices=DUTY_TYPES)   # 10HR|12HR|24HR|FLEX
    shift = StringField(choices=SHIFTS)           # DAY|NIGHT|24_HOURS
    care_role = StringField(choices=CARE_ROLES)   # NURSING|CARETAKER|BABY_CARETAKER
    ward = StringField()
    room_no = StringField()
    address = StringField()
    # Punch radius check ke liye (Open Question: prompt mein coordinates
    # explicitly nahi the — duty location admin Phase 5 mein set karega)
    latitude = FloatField(null=True)
    longitude = FloatField(null=True)
    duty_start = DateTimeField()
    duty_end = DateTimeField()
    check_in = DateTimeField(null=True)
    check_out = DateTimeField(null=True)
    duration_days = IntField(null=True)
    price_perday = IntField(null=True)  # MONEY: integer PAISE (₹1000 = 100000)
    is_active = BooleanField(default=True)
    created_at = DateTimeField(default=utcnow)

    meta = {
        "collection": "nurse_duties",
        # Phase 5: caretaker list + duty lookups nurse par
        "indexes": [{"fields": ["nurse"]}],
    }


class NurseVisit(LegacyImport):
    """Nurse ki duty ke dauran ki visit (start/complete)."""

    nurse = ReferenceField(User, required=True)
    patient = ReferenceField("PatientProfile", required=True)
    date = DateTimeField(default=utcnow)          # index: nurse + date
    status = StringField(default="ACTIVE", choices=["ACTIVE", "COMPLETED"])
    note = StringField()
    started_at = DateTimeField(default=utcnow)
    completed_at = DateTimeField(null=True)

    meta = {
        "collection": "nurse_visits",
        "indexes": [{"fields": ["nurse", "date"]}],
    }


class NurseLiveLocation(Document):
    """Nurse ki latest GPS ping — ek nurse = ek document (upsert). PHASE 3: background ping."""

    nurse = ReferenceField(User, required=True, unique=True)
    lat = FloatField(required=True)
    lng = FloatField(required=True)
    accuracy = FloatField()
    updated_at = DateTimeField(default=utcnow)

    meta = {"collection": "nurse_live_locations", "indexes": [{"fields": ["nurse"], "unique": True}]}


class NurseConsent(LegacyImport):
    """Nurse consent form — sign hota hai nurse se, admin verify karta hai.
    PHASE 4: signed consent ki PDF uploads/consents/ mein banti hai
    (pdf_path + pdf_sha256 store hote hain)."""

    nurse = ReferenceField(User, required=True, unique=True)
    shift_type = StringField()
    duty_hours = FloatField()
    salary = IntField()                 # MONEY: integer PAISE
    payment_mode = StringField()
    salary_date = StringField()          # free-form (open question: format unspecified)
    accepted_terms = BooleanField(default=False)    # accepted flag #1
    accepted_duty = BooleanField(default=False)     # accepted flag #2
    accepted_payment = BooleanField(default=False)  # accepted flag #3
    terms_html = StringField(default="")  # exact sanitized terms shown when signed
    signature = StringField()            # signature image (base64/path)
    signed_at = DateTimeField(null=True)
    admin_verified = BooleanField(default=False)    # PHASE 5: admin approve karega
    pdf_path = StringField()             # uploads/consents/... (Phase 4)
    pdf_sha256 = StringField()           # document hash (footer mein printed)
    created_at = DateTimeField(default=utcnow)

    meta = {"collection": "nurse_consents", "indexes": [{"fields": ["nurse"], "unique": True}]}


class NurseSalary(LegacyImport):
    """Monthly salary record — admin generate karta hai (idempotent nurse+month),
    payslip PDF isi se banti hai. SAAARA PAISA INTEGER PAISE mein (rule 5).

    status lifecycle: PENDING -> APPROVED | REJECTED -> PAID
    advance: nurse advance-request se; ek hi PENDING at a time (Phase 2/4)."""

    nurse = ReferenceField(User, required=True)
    month = StringField(required=True)    # "YYYY-MM"
    base = IntField(default=0)            # PAISE = present_days x rate
    advance = IntField(default=0)         # PAISE
    deductions = IntField(default=0)      # PAISE
    bonus = IntField(default=0)           # PAISE (OQ#2: formula ke liye add kiya)
    net = IntField(default=0)             # PAISE = base - advance - deductions + bonus
    status = StringField(default="PENDING")
    payment_mode = StringField()          # OQ#2: mark-paid ke liye
    payment_reference = StringField()     # OQ#2: mark-paid ke liye
    created_at = DateTimeField(default=utcnow)
    updated_at = DateTimeField(default=utcnow)

    meta = {
        "collection": "nurse_salaries",
        "indexes": [{"fields": ["nurse", "month"], "unique": True}],
    }


class NurseFaceTemplate(Document):
    """Biometric template — SIRF embeddings (one per pose), kabhi raw photos nahi.
    API response mein ye field kabhi nahi aati (privacy rule)."""

    nurse = ReferenceField(User, required=True, unique=True)
    embeddings = ListField(ListField(FloatField()), default=list)  # 6 poses x N dims
    engine = StringField()          # kaunsa engine use hua (mock|opencv|api)
    enrolled_at = DateTimeField(default=utcnow)
    updated_at = DateTimeField(default=utcnow)

    meta = {
        "collection": "nurse_face_templates",
        "indexes": [{"fields": ["nurse"], "unique": True}],
    }


class NurseAttendance(LegacyImport):
    """Ek nurse = ek record per date (unique nurse+date).
    method: FACE | MANUAL | BIOMETRIC. GPS/face_score = latest successful punch."""

    nurse = ReferenceField(User, required=True)
    date = DateField(required=True, default=lambda: utcnow().date())
    latitude = FloatField(null=True)
    longitude = FloatField(null=True)
    accuracy = FloatField(null=True)
    address = StringField()
    face_score = FloatField(null=True)
    method = StringField(choices=["FACE", "MANUAL", "BIOMETRIC"])
    punch_in_at = DateTimeField(null=True)
    punch_out_at = DateTimeField(null=True)
    device_info = StringField()

    meta = {
        "collection": "nurse_attendances",
        "indexes": [{"fields": ["nurse", "date"], "unique": True}],
    }


class FacePunchLog(Document):
    """Har punch attempt ka audit log — failures BHI (fraud review ke liye).
    NOTE: ismein kabhi base64 image ya embedding nahi hoti."""

    nurse = ReferenceField(User, required=True)
    action = StringField()          # "in" | "out" (ya attempted action)
    success = BooleanField(required=True)
    reason = StringField()          # success par None; warna machine reason
    score = FloatField(null=True)   # face similarity (failure par best-effort)
    latitude = FloatField(null=True)
    longitude = FloatField(null=True)
    created_at = DateTimeField(default=utcnow)

    meta = {
        "collection": "face_punch_logs",
        "indexes": [{"fields": ["nurse", "created_at"]}],
    }
