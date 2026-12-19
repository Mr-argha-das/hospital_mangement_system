"""Money documents: PatientBill (+BillItem), UserJoiningFees, AllPaymentsHistory,
BillCounter, DoctorSalary, StaffSalary.

RULE 5: saara paisa INTEGER PAISE mein (₹500 = 50000) — float kabhi nahi.

PatientInvoice ke baare mein: merge kiya gaya hai `PatientBill` mein —
invoice = finalized bill (unique bill_no + PDF + PAID stamp), alag document
sirf duplicate state aur sync problems banata.
"""
from datetime import datetime, timezone

from mongoengine import (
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

from app.models.patient import PatientProfile
from app.models.user import User

# Purposes / statuses (prompt diye gaye)
PAYMENT_PURPOSES = ["JOINING", "BILL", "OTHER"]
PAYMENT_STATUSES = ["CREATED", "PAID", "FAILED", "REFUNDED"]
BILL_STATUSES = ["DRAFT", "UNPAID", "PAID"]


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------- billing
class BillItem(EmbeddedDocument):
    description = StringField(required=True)
    qty = FloatField(default=1)          # units/days (paisa NAHI)
    rate = IntField(default=0)            # PAISE per unit
    amount = IntField(default=0)          # PAISE = qty x rate (rounded)


class PatientBill(LegacyImport):
    """Patient ka bill — DRAFT -> UNPAID -> PAID.
    bill_no: WC-YYYYMM-0001 (atomic counter se, count()+1 race nahi)."""

    patient = ReferenceField(PatientProfile, required=True)
    bill_no = StringField(required=True, unique=True)
    period_from = DateField()
    period_to = DateField()
    items = ListField(EmbeddedDocumentField(BillItem), default=list)
    subtotal = IntField(default=0)   # PAISE
    discount = IntField(default=0)   # PAISE (flat — percent spec nahi tha, OQ#1)
    tax = IntField(default=0)        # PAISE (flat)
    total = IntField(default=0)      # PAISE = subtotal - discount + tax
    status = StringField(default="DRAFT", choices=BILL_STATUSES)
    paid_at = DateTimeField(null=True)
    created_by = ReferenceField(User, null=True)
    created_at = DateTimeField(default=utcnow)
    updated_at = DateTimeField(default=utcnow)

    meta = {"collection": "patient_bills", "indexes": [{"fields": ["bill_no"], "unique": True}]}


class BillCounter(Document):
    """Atomic bill number sequence — har month ka apna counter."""

    month = StringField(required=True)   # "YYYYMM"
    seq = IntField(default=0)

    meta = {"collection": "bill_counters", "indexes": [{"fields": ["month"], "unique": True}]}


# ---------------------------------------------------------------- joining fee / payments
class UserJoiningFees(LegacyImport):
    """Joining-fee order ka record (status CREATED -> PAID)."""

    user = ReferenceField(User, required=True)
    amount = IntField(required=True)     # PAISE
    status = StringField(default="CREATED", choices=PAYMENT_STATUSES)
    order_id = StringField()
    payment_id = StringField()
    created_at = DateTimeField(default=utcnow)

    meta = {"collection": "user_joining_fees"}


class AllPaymentsHistory(LegacyImport):
    """Har payment ka history — unique razorpay_payment_id (duplicate webhook/verify
    double-record NAHI kar sakte). create-order par hi `PENDING-{order_id}`
    placeholder hota hai (null-null unique-index trap avoid)."""

    user = ReferenceField(User, required=True)
    purpose = StringField(choices=PAYMENT_PURPOSES)
    amount = IntField(required=True)     # PAISE
    currency = StringField(default="INR")
    razorpay_order_id = StringField()
    razorpay_payment_id = StringField()
    status = StringField(default="CREATED", choices=PAYMENT_STATUSES)
    raw_webhook = StringField()          # trimmed (max ~2000 chars)
    bill = ReferenceField(PatientBill, null=True)  # OQ#3: order<->bill link
    created_at = DateTimeField(default=utcnow)
    updated_at = DateTimeField(default=utcnow)

    meta = {
        "collection": "all_payments_history",
        "indexes": [{"fields": ["razorpay_payment_id"], "unique": True}],
    }


# ---------------------------------------------------------------- salaries (minimal)
class DoctorSalary(Document):
    """Doctor salary — minimal (Phase 4 scope: sirf model; routes Phase 5)."""

    doctor = ReferenceField(User, required=True)
    month = StringField(required=True)    # "YYYY-MM"
    base = IntField(default=0)            # PAISE
    deductions = IntField(default=0)      # PAISE
    net = IntField(default=0)             # PAISE
    status = StringField(default="PENDING")
    created_at = DateTimeField(default=utcnow)

    meta = {
        "collection": "doctor_salaries",
        "indexes": [{"fields": ["doctor", "month"], "unique": True}],
    }


class StaffSalary(Document):
    """Staff salary — minimal (same reasoning as DoctorSalary)."""

    staff = ReferenceField(User, required=True)
    month = StringField(required=True)    # "YYYY-MM"
    base = IntField(default=0)            # PAISE
    deductions = IntField(default=0)      # PAISE
    net = IntField(default=0)             # PAISE
    status = StringField(default="PENDING")
    created_at = DateTimeField(default=utcnow)

    meta = {
        "collection": "staff_salaries",
        "indexes": [{"fields": ["staff", "month"], "unique": True}],
    }
