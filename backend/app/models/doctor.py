"""Doctor domain documents: DoctorProfile, DoctorVisit."""
from datetime import datetime, timezone

from mongoengine import (
    DateTimeField,
    Document,
    ReferenceField,
    StringField,
)

from app.models.import_fields import LegacyImport

from app.models.user import User


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class DoctorProfile(LegacyImport):
    """Doctor ka profile (fields prompt ke minimal set se — open question)."""

    user = ReferenceField(User, required=True, unique=True)
    specialization = StringField()
    qualification = StringField()
    experience = StringField()          # e.g. "8 years"
    created_at = DateTimeField(default=utcnow)
    updated_at = DateTimeField(default=utcnow)

    meta = {"collection": "doctor_profiles", "indexes": [{"fields": ["user"], "unique": True}]}


class DoctorVisit(Document):
    """Doctor visit start/complete — isise 'my-patients' link banta hai."""

    doctor = ReferenceField(User, required=True)
    patient = ReferenceField("PatientProfile", required=True)
    status = StringField(default="ACTIVE", choices=["ACTIVE", "COMPLETED"])
    started_at = DateTimeField(default=utcnow)
    completed_at = DateTimeField(null=True)
    notes = StringField()

    meta = {
        "collection": "doctor_visits",
        "indexes": [{"fields": ["doctor"]}],
    }
