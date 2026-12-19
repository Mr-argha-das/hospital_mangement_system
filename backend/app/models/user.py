"""Core documents: User (+ minimal HospitalModel — User ka hospital ref isi ko point karta hai)."""
from datetime import datetime, timezone

from mongoengine import (
    BooleanField,
    DateTimeField,
    IntField,
    ListField,
    ReferenceField,
    StringField,
)

from app.models.import_fields import LegacyImport


class Role:
    """App ke saare roles (fixed list)."""

    ADMIN = "ADMIN"
    NURSE = "NURSE"
    DOCTOR = "DOCTOR"
    PATIENT = "PATIENT"
    RELATIVE = "RELATIVE"
    STAFF = "STAFF"
    ALL = [ADMIN, NURSE, DOCTOR, PATIENT, RELATIVE, STAFF]


def utcnow() -> datetime:
    """Naive UTC now — MongoEngine/pymongo ke saath consistent rehta hai."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class HospitalModel(LegacyImport):
    name = StringField(required=True, max_length=200)
    address = StringField(max_length=500)
    phone = StringField(max_length=15)
    email = StringField(max_length=120)
    is_active = BooleanField(default=True)
    created_at = DateTimeField(default=utcnow)

    meta = {"collection": "hospitals"}


class User(LegacyImport):
    """Har account ka single source of truth.

    password_hash: pbkdf2_sha256 hash — plain password kabhi store nahi.
    token_version: kill-switch — bump karo aur user ke saare JWT mar jate hain
                   (block, logout-everywhere, password change).
    admin_permissions: khali list = super admin (full access).
    """

    role = StringField(required=True, choices=Role.ALL)
    phone = StringField(required=True, unique=True)  # hamesha normalised (10 digit)
    password_hash = StringField(null=True)           # OTP-only users ke liye null
    token_version = IntField(default=0)

    otp_code = StringField(null=True)    # hashed OTP (short-lived, 10 min)
    otp_expires = DateTimeField(null=True)

    is_active = BooleanField(default=True)
    last_login = DateTimeField(null=True)
    deleted_at = DateTimeField(null=True)  # soft delete-account

    name = StringField(max_length=200)
    father_name = StringField(max_length=200)
    email = StringField(max_length=120)

    hospital = ReferenceField(HospitalModel, null=True)

    # Admin panel fields
    admin_role_name = StringField(max_length=100, null=True)
    admin_permissions = ListField(StringField(), default=list)  # khali = super admin

    created_at = DateTimeField(default=utcnow)
    updated_at = DateTimeField(default=utcnow)

    meta = {
        "collection": "users",
        "indexes": [
            {"fields": ["phone"], "unique": True},
            # Phase 5 panel lists: role + active/blocked filters
            {"fields": ["role", "is_active"]},
        ],
    }

    def bump_token_version(self) -> None:
        """Saare live tokens invalid — kill-switch."""
        self.token_version = int(self.token_version or 0) + 1

    def __str__(self) -> str:
        return f"{self.role}:{self.phone}"
