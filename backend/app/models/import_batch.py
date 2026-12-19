"""Data Import — ImportBatch: ek upload = ek batch.

Status: QUEUED -> RUNNING -> DONE | FAILED  (-> ROLLED_BACK)
Spec: only ONE import runs at a time — `ImportBatch.running()` lock.
PII rule: yahan kabhi row data / phone / Aadhaar nahi — sirf counters + hash.
"""
from datetime import datetime, timezone

from mongoengine import (
    BooleanField,
    DateTimeField,
    DictField,
    Document,
    IntField,
    ListField,
    ReferenceField,
    StringField,
)

from app.models.user import User


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ImportBatch(Document):
    STATUS_QUEUED = "QUEUED"
    STATUS_RUNNING = "RUNNING"
    STATUS_DONE = "DONE"
    STATUS_FAILED = "FAILED"
    STATUS_ROLLED_BACK = "ROLLED_BACK"
    BATCH_STATUSES = [
        STATUS_QUEUED,
        STATUS_RUNNING,
        STATUS_DONE,
        STATUS_FAILED,
        STATUS_ROLLED_BACK,
    ]

    status = StringField(default=STATUS_QUEUED, choices=BATCH_STATUSES)

    # kaun chalaya (admin) — phone/PII nahi, sirf display
    created_by = ReferenceField(User, null=True)
    created_by_name = StringField(max_length=200)

    # file (private storage; batch finish ke baad delete)
    file_name = StringField(max_length=255)
    file_hash = StringField(max_length=64)   # sha256 — audit/dedupe
    file_path = StringField(max_length=500)

    # plan snapshot (confirm step se)
    selected_sheets = ListField(StringField(), default=list)
    include_closed = BooleanField(default=True)
    billing_enabled = BooleanField(default=False)
    payments_enabled = BooleanField(default=False)

    # per-sheet counters: {sheet: {create, merge, skip, error, warning}}
    counters = DictField(default=dict)
    created_count = IntField(default=0)
    merged_count = IntField(default=0)
    skipped_count = IntField(default=0)
    error_count = IntField(default=0)
    warning_count = IntField(default=0)

    started_at = DateTimeField(null=True)
    finished_at = DateTimeField(null=True)

    # reports (private, 7 din baad delete)
    report_path = StringField(max_length=500)
    error_report_path = StringField(max_length=500)

    # failure info — position (sheet+row number), KABHI row contents nahi
    error_message = StringField()
    failed_position = StringField(max_length=200)

    created_at = DateTimeField(default=utcnow)

    meta = {
        "collection": "import_batches",
        "indexes": [
            {"fields": ["status"]},
            {"fields": ["file_hash"]},
            {"fields": ["created_at"]},
        ],
    }

    @classmethod
    def running(cls) -> "ImportBatch | None":
        """Single-import lock — doosra upload friendly message ke saath rukta hai."""
        return cls.objects(status=cls.STATUS_RUNNING).first()

    def sheet_counter(self, sheet: str) -> dict:
        return self.counters.get(sheet) or {
            "create": 0,
            "merge": 0,
            "skip": 0,
            "error": 0,
            "warning": 0,
        }
