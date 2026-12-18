"""Staff domain document: StaffProfile."""
from datetime import datetime, timezone

from mongoengine import DateTimeField, Document, ReferenceField, StringField

from app.models.user import User


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class StaffProfile(Document):
    """Staff apply karta hai (POST /staff/apply), profile GET/PUT.
    Approval status prompt mein specified nahi — admin phase mein zarurat pade to add hoga (open question)."""

    user = ReferenceField(User, required=True, unique=True)
    designation = StringField()
    department = StringField()
    created_at = DateTimeField(default=utcnow)
    updated_at = DateTimeField(default=utcnow)

    meta = {"collection": "staff_profiles", "indexes": [{"fields": ["user"], "unique": True}]}
