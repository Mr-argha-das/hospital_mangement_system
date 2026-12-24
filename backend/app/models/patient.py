"""Patient domain documents: PatientProfile, PatientDailyNote, PatientVitals,
PatientMedication, RelativeAccess."""
import uuid
from datetime import datetime, timezone

from mongoengine import (
    DateField,
    DateTimeField,
    Document,
    EmbeddedDocument,
    EmbeddedDocumentField,
    BooleanField,
    FloatField,
    ListField,
    ReferenceField,
    StringField,
)

from app.models.import_fields import LegacyImport

from app.models.user import User

# Relative ko kitne hi sections ki access milti hai — sirf ye values allowed hain
RELATIVE_PERMISSIONS = ["profile", "vitals", "notes", "medications", "documents"]

# Patient lifecycle status (admin tri-state list + status change):
#   OPEN   = active case (shown as Active in admin), login enabled
#   CLOSED = case band / discharged (login rehta hai)
#   BLOCKED = login disabled (user.is_active False ke saath sync)
PATIENT_STATUSES = ["OPEN", "CLOSED", "BLOCKED"]
PATIENT_STATUS_LABELS = {"OPEN": "Active", "CLOSED": "Closed", "BLOCKED": "Blocked"}


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class PatientDocument(EmbeddedDocument):
    doc_id = StringField(required=True, default=lambda: uuid.uuid4().hex)
    title = StringField(required=True)
    file_url = StringField(required=True)
    uploaded_at = DateTimeField(default=utcnow)


class PatientProfile(LegacyImport):
    """Patient ka profile. Prompt mein fields enumerate nahi the — minimal set
    (open question): name, age, gender, address, diagnosis + documents CRUD."""

    user = ReferenceField(User, required=True, unique=True)
    name = StringField(max_length=200)
    age = FloatField(null=True)
    gender = StringField(max_length=20)
    address = StringField(max_length=500)
    diagnosis = StringField(max_length=1000)
    father_husband = StringField(max_length=200)
    relative_number = StringField(max_length=15)
    alternative_number = StringField(max_length=15)
    documents = ListField(EmbeddedDocumentField(PatientDocument), default=list)
    # Purane docs mein field missing -> default OPEN (read + filter dono par)
    status = StringField(default="OPEN", choices=PATIENT_STATUSES)
    # Soft archive is separate from case lifecycle status (OPEN/CLOSED/BLOCKED).
    is_archived = BooleanField(default=False)
    # Data Import: service window (workbook se) — status yahin se DERIVE
    # hota hai (service_end <= aaj => CLOSED), duplicate flag NAHI.
    service_start = DateField(null=True)
    service_end = DateField(null=True)
    created_at = DateTimeField(default=utcnow)
    updated_at = DateTimeField(default=utcnow)

    meta = {"collection": "patient_profiles", "indexes": [{"fields": ["user"], "unique": True}]}


class PatientDailyNote(LegacyImport):
    """Roz ka caretaker/nurse note."""

    patient = ReferenceField(PatientProfile, required=True)
    content = StringField(required=True)
    recorded_at = DateTimeField(default=utcnow)
    recorded_by = ReferenceField(User, null=True)

    meta = {"collection": "patient_daily_notes"}


class PatientVitals(LegacyImport):
    """Vitals snapshot. Numeric fields float; baaki text notes (quantities etc.)."""

    patient = ReferenceField(PatientProfile, required=True)
    bp = StringField()                    # e.g. "120/80"
    pulse = FloatField()                  # bpm
    temperature = FloatField()
    spo2 = FloatField()                   # %
    rbs = FloatField()                    # random blood sugar
    bipap_ventilator = StringField()
    iv_fluids = StringField()
    suction = StringField()
    feeding_tube = StringField()
    vomit_aspirate = StringField()
    urine = StringField()
    stool = StringField()
    other = StringField()
    recorded_at = DateTimeField(default=utcnow)
    recorded_by = ReferenceField(User, null=True)

    meta = {
        "collection": "patient_vitals",
        "indexes": [{"fields": ["patient", "recorded_at"]}],
    }


class PatientMedication(LegacyImport):
    """Medication entry — nurse add karti hai ya doctor prescribe karta hai."""

    patient = ReferenceField(PatientProfile, required=True)
    medicine_name = StringField(required=True)
    dosage = StringField()
    frequency = StringField()
    notes = StringField()
    prescribed_by = ReferenceField(User, null=True)
    created_at = DateTimeField(default=utcnow)

    meta = {"collection": "patient_medications"}


class RelativeAccess(Document):
    """Relative ki patient-data request — admin APPROVE karega (Phase 5),
    uske baad hi approved permissions ke sections dikhte hain."""

    relative = ReferenceField(User, required=True)
    patient = ReferenceField(PatientProfile, required=True)
    permissions = ListField(StringField(), default=list)  # subset of RELATIVE_PERMISSIONS
    status = StringField(default="PENDING", choices=["PENDING", "APPROVED"])
    created_at = DateTimeField(default=utcnow)

    meta = {
        "collection": "relative_accesses",
        # ek relative + ek patient = ek request (duplicate -> 409)
        "indexes": [{"fields": ["relative", "patient"], "unique": True}],
    }
