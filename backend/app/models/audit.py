"""Phase 5 — AdminAuditLog: har create/update/delete/approve/reject/export/login.
Viewer page module `settings` mein (group f)."""
from datetime import datetime, timezone

from mongoengine import DateTimeField, Document, ReferenceField, StringField

from app.models.user import User


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class AdminAuditLog(Document):
    """Audit trail — kaunsa admin, kya kiya, kis module mein, kis target par."""

    admin = ReferenceField(User, required=True)
    action = StringField(required=True)   # login/logout/create/update/delete/approve/...
    module = StringField(required=True)   # 26 modules
    target_id = StringField()             # target document id (string)
    ip = StringField()
    summary = StringField()
    created_at = DateTimeField(default=utcnow)

    meta = {
        "collection": "admin_audit_logs",
        "indexes": [
            "-created_at",
            "module",
            "admin",
        ],
    }
