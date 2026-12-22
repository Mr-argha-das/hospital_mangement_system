"""Ops documents: Medicine (master), Complaint.
Complaint ke routes PHASE 4 mein aayenge (# PHASE 4)."""
from datetime import datetime, timezone

from mongoengine import (
    BooleanField,
    DateField,
    DateTimeField,
    DictField,
    Document,
    FloatField,
    IntField,
    ReferenceField,
    StringField,
)

from app.models.import_fields import LegacyImport

from app.models.user import User


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Medicine(Document):
    """Medicine master — doctor prescribe karte waqt isi se pick karta hai
    (ya free-text likh sakta hai). List/search: koi bhi logged-in role;
    create/update: sirf admin (permission module: medicine)."""

    name = StringField(required=True, max_length=200)
    generic_name = StringField(max_length=200)
    form = StringField(max_length=50)        # tablet/syrup/injection (free-form)
    strength = StringField(max_length=50)
    manufacturer = StringField(max_length=200)
    is_active = BooleanField(default=True)
    created_at = DateTimeField(default=utcnow)

    meta = {"collection": "medicines"}


class Lead(LegacyImport):
    """Lead (enquiry) master — Phase 5 panel CRUD. HARD DELETE allowed
    (spec: hard delete sirf medicine/leads) + audit. Fields OQ — spec mein
    naam prescribed nahi the; minimal practical set:
    name, phone, source (free string: walk-in/referral/web), status,
    notes."""

    name = StringField(required=True, max_length=200)
    phone = StringField(max_length=15)
    source = StringField(max_length=50)
    status = StringField(default="NEW",
                         choices=["NEW", "CONTACTED", "CONVERTED", "LOST"])
    notes = StringField(default="")
    created_at = DateTimeField(default=utcnow)
    updated_at = DateTimeField(default=utcnow)

    meta = {"collection": "leads", "indexes": [{"fields": ["phone"]}]}


class Equipment(LegacyImport):
    """Equipment master — Phase 5 panel CRUD (soft workflow: status change,
    koi hard delete nahi). Status workflow spec se: AVAILABLE -> IN_USE ->
    MAINTENANCE -> RETIRED (free transitions, OQ)."""

    name = StringField(required=True, max_length=200)
    category = StringField(max_length=80)    # bed/monitor/pump... free string
    asset_tag = StringField(max_length=50)    # inventory code (optional)
    status = StringField(default="AVAILABLE",
                         choices=["AVAILABLE", "IN_USE", "MAINTENANCE", "RETIRED"])
    location = StringField(max_length=200)
    created_at = DateTimeField(default=utcnow)
    updated_at = DateTimeField(default=utcnow)

    meta = {"collection": "equipment", "indexes": [{"fields": ["asset_tag"]}]}


class EquipmentAssignment(Document):
    """Historical link between an equipment item and a patient."""

    equipment = ReferenceField(Equipment, required=True)
    patient = ReferenceField("PatientProfile", required=True)
    assigned_at = DateTimeField(default=utcnow)
    returned_at = DateTimeField(null=True)
    assigned_by = ReferenceField(User, null=True)
    returned_by = ReferenceField(User, null=True)
    # The rate and term are captured per assignment so later master-data edits
    # cannot change historical patient charges. Amounts are stored in paise.
    rate_paise = IntField(default=0)
    billing_basis = StringField(default="DAY", choices=["DAY", "MONTH"])
    start_date = DateField(null=True)
    end_date = DateField(null=True)
    total_amount_paise = IntField(default=0)

    meta = {
        "collection": "equipment_assignments",
        "indexes": [
            {"fields": ["equipment", "returned_at"]},
            {"fields": ["patient", "assigned_at"]},
        ],
    }


class Complaint(Document):
    """Complaint ticket — trigger/resolve ke routes PHASE 4 mein (# PHASE 4)."""

    filed_by = ReferenceField(User, required=True)
    subject = StringField(required=True, max_length=300)
    description = StringField()
    status = StringField(default="OPEN")
    created_at = DateTimeField(default=utcnow)

    meta = {"collection": "complaints"}


class SOSAlert(Document):
    """SOS trigger — sirf legal transitions: OPEN -> ACKNOWLEDGED -> RESOLVED."""

    user = ReferenceField(User, required=True)
    patient = ReferenceField("PatientProfile", null=True)  # optional
    latitude = FloatField(null=True)
    longitude = FloatField(null=True)
    message = StringField()
    status = StringField(default="OPEN", choices=["OPEN", "ACKNOWLEDGED", "RESOLVED"])
    resolved_by = ReferenceField(User, null=True)
    resolved_at = DateTimeField(null=True)
    resolution_note = StringField()          # Phase 5: resolve-with-note (OQ #4)
    created_at = DateTimeField(default=utcnow)

    meta = {"collection": "sos_alerts", "indexes": [{"fields": ["user", "created_at"]}]}


class Notification(LegacyImport):
    """In-app notification (FCM push alag — fcm_service)."""

    user = ReferenceField(User, required=True)
    title = StringField(required=True)
    body = StringField()
    data = DictField(default=dict)
    is_read = BooleanField(default=False)
    created_at = DateTimeField(default=utcnow)

    meta = {"collection": "notifications", "indexes": [{"fields": ["user", "created_at"]}]}


class FCMToken(Document):
    """Ek user = bahut se devices (unique token per device). Invalid tokens
    broadcast ke baad FCM ki report se delete ho jate hain."""

    user = ReferenceField(User, required=True)
    token = StringField(required=True, unique=True)
    platform = StringField()          # free string: android|ios|web (OQ)
    updated_at = DateTimeField(default=utcnow)

    meta = {"collection": "fcm_tokens", "indexes": [{"fields": ["token"], "unique": True}]}
