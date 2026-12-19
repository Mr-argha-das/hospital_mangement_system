"""Data Import - apply plan (stage c): idempotent upsert + rollback.

ID strategy (spec):
  - har doc par legacy_id + import_batch_id
  - re-upload: legacy_id mila to SKIP (zero duplicates)
  - refs -> in-memory legacy_id -> ObjectId map se rewrite
  - existing user by phone: MERGE (overwrite NAHI, sirf blanks fill)
  - dependency order me import; rollback sirf batch-created docs delete
"""
import csv
import logging
from pathlib import Path
from typing import Any

from bson import ObjectId
from mongoengine import Document

from app.models.doctor import DoctorProfile
from app.models.import_batch import ImportBatch
from app.models.money import (
    AllPaymentsHistory,
    PatientBill,
    UserJoiningFees,
)
from app.models.nurse import (
    NurseAttendance,
    NurseConsent,
    NurseDuty,
    NurseProfile,
    NurseSalary,
    NurseVisit,
)
from app.models.ops import Equipment, Lead, Notification
from app.models.patient import (
    PatientDailyNote,
    PatientDocument,
    PatientMedication,
    PatientProfile,
    PatientVitals,
)
from app.models.settings import SiteSettings
from app.models.user import HospitalModel, User
from app.services.import_service import cleaning as clean
from app.services.import_service.dry_run import build_plan
from app.services.import_service.parser import ImportFileError, parse_workbook

logger = logging.getLogger("data_import")

# dependency order - parents pehle, dependants baad me (rollback reverse)
IMPORT_ORDER: list[tuple[str, type[Document]]] = [
    ("hospital_model", HospitalModel),
    ("equipment_table", Equipment),
    ("user", User),
    ("patient_profile", PatientProfile),
    ("nurse_profile", NurseProfile),
    ("doctor_profile", DoctorProfile),
    ("nurse_duty", NurseDuty),
    ("nurse_attendance", NurseAttendance),
    ("nurse_visit", NurseVisit),
    ("nurse_consent", NurseConsent),
    ("nurse_salary", NurseSalary),
    ("patient_vitals", PatientVitals),
    ("patient_daily_note", PatientDailyNote),
    ("patient_medication", PatientMedication),
    ("lead", Lead),
    ("notification", Notification),
    ("patient_bill", PatientBill),
    ("all_payments_history", AllPaymentsHistory),
    ("user_joining_fees", UserJoiningFees),
    ("site_settings", SiteSettings),
]

# cleaned dict keys jo legacy id (24-hex) -> ObjectId banenge
REF_FIELDS = {
    "user", "nurse", "patient", "hospital", "recorded_by",
    "prescribed_by", "bill", "resolved_by",
}

CHUNK = 200
MAX_CONSECUTIVE_FAILURES = 25

_HEX = set("0123456789abcdef")


def _is_hex24(v: Any) -> bool:
    return (
        isinstance(v, str) and len(v) == 24 and all(c in _HEX for c in v)
    )


def run_batch(batch_id: str) -> None:
    """Background task: parse -> plan -> apply. Idempotent + chunked."""
    batch = ImportBatch.objects(id=ObjectId(batch_id)).first()
    if batch is None or batch.status != ImportBatch.STATUS_RUNNING:
        return
    try:
        _run(batch)
    except Exception as exc:  # noqa: BLE001 - batch ko hi fail karna hai
        # PII rule: sirf exception TYPE + safe message (row data kabhi nahi)
        msg = str(exc) if isinstance(exc, ImportFileError) else type(exc).__name__
        batch.status = ImportBatch.STATUS_FAILED
        batch.error_message = msg[:300]
        batch.finished_at = _now()
        batch.save()
        _audit_finish(batch, "import_failed")
        logger.exception("import batch %s failed", batch.id)


def _run(batch: ImportBatch) -> None:
    parsed = parse_workbook(batch.file_path)
    plan = build_plan(
        parsed,
        include_closed=batch.include_closed,
        billing_enabled=batch.billing_enabled,
        payments_enabled=batch.payments_enabled,
        selected=set(batch.selected_sheets or []),
    )

    id_map: dict[str, ObjectId] = {}          # legacy -> new
    counters: dict[str, dict[str, int]] = {}
    consecutive_failures = 0
    first_failure_pos = ""

    for sheet_key, cls in IMPORT_ORDER:
        sheet_plan = next(
            (sp for sp in plan.sheet_plans
             if sp.name.strip().lower() == sheet_key),
            None,
        )
        if sheet_plan is None:
            continue
        counts = {"create": 0, "merge": 0, "skip": 0, "error": 0,
                  "warning": 0}
        rows = [r for r in sheet_plan.rows
                if r.action in ("create", "merge") and r.cleaned]
        # plan-level errors/skips bhi counter me
        for r in sheet_plan.rows:
            if r.action in ("error", "skip"):
                counts[r.action] += 1

        for i in range(0, len(rows), CHUNK):
            for rr in rows[i:i + CHUNK]:
                try:
                    action = _apply_row(batch, cls, rr, id_map)
                    counts[action] += 1
                    consecutive_failures = 0
                except Exception as e:  # noqa: BLE001
                    # PII: sirf exception TYPE log hota hai (values kabhi nahi)
                    counts["error"] += 1
                    consecutive_failures += 1
                    if not first_failure_pos:
                        first_failure_pos = f"{rr.sheet} row {rr.row_number}"
                    logger.warning(
                        "import row failed: %s row %s (%s)",
                        rr.sheet, rr.row_number, type(e).__name__,
                    )
                    if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                        batch.status = ImportBatch.STATUS_FAILED
                        batch.failed_position = first_failure_pos
                        batch.error_message = (
                            "Too many consecutive row failures - import stopped"
                        )
                        batch.counters = counters
                        batch.save()
                        return
        if any(counts.values()):
            counters[sheet_key] = counts

    # warnings bhi counter me (sirf jinke rows hain - never/README nahi)
    for sp in plan.sheet_plans:
        if not sp.rows:
            continue
        key = sp.name.strip().lower()
        c = counters.setdefault(
            key, {"create": 0, "merge": 0, "skip": 0, "error": 0,
                  "warning": 0},
        )
        c["warning"] = sum(1 for r in sp.rows if r.warnings)

    batch.counters = counters
    batch.created_count = sum(c["create"] for c in counters.values())
    batch.merged_count = sum(c["merge"] for c in counters.values())
    batch.skipped_count = sum(c["skip"] for c in counters.values())
    batch.error_count = sum(c["error"] for c in counters.values())
    batch.warning_count = sum(c["warning"] for c in counters.values())
    batch.status = ImportBatch.STATUS_DONE
    batch.finished_at = _now()
    batch.failed_position = first_failure_pos
    _write_report(batch, plan)
    batch.save()
    _audit_finish(batch, "import_finish")
    _cleanup_old_reports()
    _delete_uploaded_file(batch)


# ---------------------------------------------------------------- apply
def _apply_row(batch, cls, rr, id_map) -> str:
    legacy = rr.legacy_id
    # idempotency: pehle se import ho chuka -> skip (0 duplicates)
    if legacy:
        existing_by_legacy = cls.objects(legacy_id=legacy).first()
        if existing_by_legacy is not None:
            id_map[legacy] = existing_by_legacy.id
            return "skip"

    kwargs = dict(rr.cleaned or {})
    existing_id = kwargs.pop("_existing_id", None)

    # refs: legacy id -> new ObjectId
    for k, v in list(kwargs.items()):
        if k in REF_FIELDS and _is_hex24(v):
            new_id = id_map.get(v)
            if new_id is None:
                raise ValueError(f"unresolved reference {k}")
            kwargs[k] = new_id

    if existing_id is not None:
        # MERGE: live doc ko kabhi overwrite nahi - sirf blanks fill
        doc = cls.objects(id=ObjectId(existing_id)).first()
        if doc is None:
            raise ValueError("merge target missing")
        for k, v in kwargs.items():
            if k in REF_FIELDS:
                # ref blanks: existing ref None ho tohi set
                if getattr(doc, k, None) is None and v is not None:
                    setattr(doc, k, v)
                continue
            cur = getattr(doc, k, None)
            if cur is None or cur == "" or cur == []:
                if v is not None:
                    setattr(doc, k, v)
        # merged docs par import_batch_id NAHI (spec: rollback merged ko
        # kabhi delete nahi karta) - legacy_id se re-upload idempotent
        doc.legacy_id = legacy
        doc.save()
        if legacy:
            id_map[legacy] = doc.id
        return "merge"

    # embedded conversions (old export ke strings/floats -> strict types)
    if cls is PatientProfile and kwargs.get("documents"):
        from datetime import datetime as _dt
        docs = []
        for d in kwargs["documents"]:
            if isinstance(d, dict) and d.get("title") and d.get("file_url"):
                item = {
                    "title": str(d["title"])[:200],
                    "file_url": str(d["file_url"])[:500],
                }
                if d.get("doc_id"):
                    item["doc_id"] = str(d["doc_id"])[:64]
                ua = d.get("uploaded_at")
                if isinstance(ua, str):
                    try:
                        ua = clean.cell_date(ua)
                    except clean.CellError:
                        ua = None
                if isinstance(ua, _dt):
                    item["uploaded_at"] = ua
                docs.append(PatientDocument(**item))
        kwargs["documents"] = docs
    if cls is PatientBill and kwargs.get("items"):
        from app.models.money import BillItem
        items = []
        for it in kwargs["items"]:
            if isinstance(it, dict) and it.get("description"):
                def _num(v, default):
                    try:
                        return float(v)
                    except (TypeError, ValueError):
                        return default
                items.append(BillItem(
                    description=str(it["description"])[:300],
                    qty=_num(it.get("qty"), 1.0),
                    rate=int(_num(it.get("rate"), 0)),
                    amount=int(_num(it.get("amount"), 0)),
                ))
        kwargs["items"] = items

    # user: unique phone trap - plan ke baad bhi live conflict ho sakta hai
    if cls is User:
        dup = User.objects(phone=kwargs.get("phone")).first()
        if dup is not None:
            for k, v in kwargs.items():
                cur = getattr(dup, k, None)
                if cur is None or cur == "" or cur == []:
                    if v is not None:
                        setattr(dup, k, v)
            dup.legacy_id = legacy
            dup.save()
            if legacy:
                id_map[legacy] = dup.id
            return "merge"

    kwargs["legacy_id"] = legacy
    kwargs["import_batch_id"] = str(batch.id)
    doc = cls(**kwargs).save()
    if legacy:
        id_map[legacy] = doc.id
    return "create"


def _now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _audit_finish(batch: ImportBatch, action: str) -> None:
    """Audit: sirf counts + hash (row data / PII kabhi nahi)."""
    try:
        if batch.created_by is None:
            return
        from app.services.audit_service import log_audit
        log_audit(
            None, batch.created_by, action=action, module="imports",
            target_id=str(batch.id),
            summary=(
                f"hash={(batch.file_hash or '')[:12]} "
                f"created={batch.created_count} merged={batch.merged_count} "
                f"skipped={batch.skipped_count} errors={batch.error_count} "
                f"warnings={batch.warning_count}"
            ),
        )
    except Exception:  # pragma: no cover - audit fail batch na roke
        pass


# ---------------------------------------------------------------- report
def reports_dir() -> Path:
    base = Path(__file__).resolve().parents[3] / "app" / "uploads"
    d = base / "import_reports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def uploads_dir() -> Path:
    base = Path(__file__).resolve().parents[3] / "app" / "uploads"
    d = base / "imports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _write_report(batch: ImportBatch, plan) -> None:
    """CSV - PII masked (mask_for_csv: phone bhi ****1234)."""
    path = reports_dir() / f"{batch.id}.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["sheet", "row", "action", "reason", "warnings",
                    "error", "data"])
        for sp in plan.sheet_plans:
            for r in sp.rows:
                w.writerow([
                    r.sheet, r.row_number, r.action, r.reason,
                    "; ".join(r.warnings), r.error,
                    str(clean.mask_for_csv(r.display))[:500],
                ])
    batch.report_path = str(path)


def _delete_uploaded_file(batch: ImportBatch) -> None:
    try:
        if batch.file_path:
            Path(batch.file_path).unlink(missing_ok=True)
    except OSError:  # pragma: no cover
        pass


def _cleanup_old_reports() -> None:
    """Reports 7 din baad delete (spec)."""
    import time
    cutoff = time.time() - 7 * 24 * 3600
    try:
        for p in reports_dir().glob("*.csv"):
            if p.stat().st_mtime < cutoff:
                p.unlink(missing_ok=True)
    except OSError:  # pragma: no cover
        pass


# ---------------------------------------------------------------- rollback
class RollbackRefused(Exception):
    """Live data batch-created docs par depend karti hai - rollback mana."""


DEPENDENT_CHECKS: list[tuple[type[Document], str, list[type[Document]]]] = [
    # (dependant class, ref field, kis classes ke created docs par)
    (NurseDuty, "nurse", [User]),
    (NurseDuty, "patient", [PatientProfile]),
    (NurseAttendance, "nurse", [User]),
    (NurseVisit, "nurse", [User]),
    (NurseVisit, "patient", [PatientProfile]),
    (NurseConsent, "nurse", [User]),
    (NurseSalary, "nurse", [User]),
    (PatientVitals, "patient", [PatientProfile]),
    (PatientDailyNote, "patient", [PatientProfile]),
    (PatientMedication, "patient", [PatientProfile]),
    (Notification, "user", [User]),
    (PatientBill, "patient", [PatientProfile]),
    (AllPaymentsHistory, "user", [User]),
    (UserJoiningFees, "user", [User]),
]


def rollback_batch(batch: ImportBatch) -> int:
    """Sirf batch-created docs delete (reverse order). Live dependants ho
    to RollbackRefused - clear explanation ke saath."""
    if batch.status == ImportBatch.STATUS_ROLLED_BACK:
        raise RollbackRefused("Batch already rolled back")
    if batch.status == ImportBatch.STATUS_RUNNING:
        raise RollbackRefused("Import abhi chal raha hai - rukne do")

    bid = str(batch.id)

    # 1) dependency guard: batch-created parents par koi NON-batch doc zinda?
    for cls, ref, parents in DEPENDENT_CHECKS:
        parent_ids = []
        for pcls in parents:
            parent_ids.extend(
                d.id for d in pcls.objects(import_batch_id=bid).only("id")
            )
        if not parent_ids:
            continue
        live = cls.objects(**{
            f"{ref}__in": parent_ids,
            "import_batch_id__ne": bid,
        }).count()
        if live:
            raise RollbackRefused(
                f"{cls.__name__} mein {live} row(s) is import ke documents "
                f"par depend karti hain jo baad mein bani hain - pehle unhe "
                f"hatayein, phir rollback karein"
            )

    # 2) reverse dependency order me delete
    deleted = 0
    for sheet_key, cls in reversed(IMPORT_ORDER):
        n = cls.objects(import_batch_id=bid).delete()
        deleted += n or 0

    batch.status = ImportBatch.STATUS_ROLLED_BACK
    batch.save()
    return deleted
