"""Data Import — dry run / preview plan (stage b). KUCH BHI LIKHTA NAHI.

Per sheet: Create / Merge / Skip / Error / Warning counts + row-level
results (masked display). Decisions cascade: user -> profile -> dependants.

Rules (spec):
  - ADMIN users never; other roles (RELATIVE/STAFF) skip
  - phone: invalid -> error; duplicate in file -> first wins, rest skip
  - existing live user -> MERGE (fill blanks only, never overwrite)
  - closed = service_end date <= today; include_closed=False -> patient +
    dependants skipped (counted in report)
  - blank name -> warning "Name missing" (import still)
  - dangling ref -> dependent row error (parent ka row nahi)
  - enums validate -> error with allowed values (silent coerce NAHI)
  - test-data heuristic -> warning, drop KABHI nahi
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from app.models.user import User
from app.services.import_service import cleaning as clean
from app.services.import_service import sheets as sheetreg
from app.services.import_service.parser import ParsedWorkbook
from app.services.import_service.sheets import (
    GROUP_BILLING,
    STATUS_MATCHED,
    detect_sheets,
)

ACTION_CREATE = "create"
ACTION_MERGE = "merge"
ACTION_SKIP = "skip"
ACTION_ERROR = "error"

ROLES_IMPORTED = ("NURSE", "PATIENT", "DOCTOR")

# enum choices (model se) — unknown value = row error
DUTY_TYPES = ["10HR", "12HR", "24HR", "FLEX"]
SHIFTS = ["DAY", "NIGHT", "24_HOURS"]
CARE_ROLES = ["NURSING", "CARETAKER", "BABY_CARETAKER", "OTHER"]
ATTENDANCE_METHODS = ["FACE", "MANUAL", "BIOMETRIC"]
LEAD_STATUSES = ["NEW", "CONTACTED", "CONVERTED", "LOST"]
EQUIPMENT_STATUSES = ["AVAILABLE", "IN_USE", "MAINTENANCE", "RETIRED"]
BILL_STATUSES = ["DRAFT", "UNPAID", "PAID"]
VISIT_STATUSES = ["ACTIVE", "COMPLETED"]


@dataclass
class RowResult:
    sheet: str
    row_number: int
    action: str
    reason: str = ""
    warnings: list[str] = field(default_factory=list)
    error: str = ""
    legacy_id: str = ""
    cleaned: dict[str, Any] | None = None   # create/merge ke liye
    display: dict[str, Any] = field(default_factory=dict)


@dataclass
class SheetPlan:
    name: str
    status: str
    entity: str
    group: str
    note: str = ""
    rows: list[RowResult] = field(default_factory=list)

    @property
    def counts(self) -> dict[str, int]:
        c = {"create": 0, "merge": 0, "skip": 0, "error": 0, "warning": 0}
        for r in self.rows:
            c[r.action] += 1
            if r.warnings:
                c["warning"] += 1
        return c


@dataclass
class DryRunPlan:
    sheet_plans: list[SheetPlan] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    include_closed: bool = True

    @property
    def totals(self) -> dict[str, int]:
        c = {"create": 0, "merge": 0, "skip": 0, "error": 0, "warning": 0}
        for sp in self.sheet_plans:
            for k, v in sp.counts.items():
                c[k] += v
        return c


# ---------------------------------------------------------------- helpers
def _enum(v: Any, allowed: list[str], field_name: str) -> str | None:
    s = clean.cell_str(v)
    if not s:
        return None
    if s not in allowed:
        raise clean.CellError(
            f"unknown {field_name} '{s[:20]}' (allowed: {', '.join(allowed)})"
        )
    return s


def _oid(v: Any) -> str | None:
    s = clean.cell_str(v)
    return s.lower() if s else None


def _hex24(s: str | None) -> bool:
    return bool(s) and len(s) == 24 and all(c in "0123456789abcdef" for c in s)


# ---------------------------------------------------------------- plan
def build_plan(
    parsed: ParsedWorkbook,
    *,
    include_closed: bool = True,
    billing_enabled: bool = False,
    payments_enabled: bool = False,
    selected: set[str] | None = None,
) -> DryRunPlan:
    today = date.today()
    plan = DryRunPlan(include_closed=include_closed)
    plan.notes = [
        "Imported users ka koi password nahi hain — login phone + OTP se hoga.",
        "Document/photo files workbook mein nahi hain — sirf server paths "
        "import honge (missing file = warning).",
    ]

    detections = detect_sheets(parsed)
    # parents pehle: user -> profiles -> dependants (workbook order matter
    # nahi karna chahiye — decisions cascade hain)
    _PARENT_ORDER = ["user", "patient_profile", "nurse_profile", "doctor_profile"]
    detections = sorted(
        enumerate(detections),
        key=lambda pair: (
            _PARENT_ORDER.index(pair[1].name.strip().lower())
            if pair[1].name.strip().lower() in _PARENT_ORDER
            else len(_PARENT_ORDER),
            pair[0],
        ),
    )
    detections = [d for _, d in detections]

    # file-wide id maps (ref resolution — spec rule 8: user OR profile id)
    file_ids: dict[str, str] = {}          # oid -> sheet_key
    for key in ("user", "patient_profile", "nurse_profile", "doctor_profile"):
        sh = parsed.sheet(key)
        if not sh:
            continue
        for r in sh.rows:
            oid = _oid(r.values.get("_id"))
            if oid:
                file_ids[oid] = key

    # profile oid -> user oid (ref user id bhi ho sakta hai, profile id bhi)
    profile_user: dict[str, str] = {}
    # patient user oid -> patient_profile oid (patient ref user id se bhi)
    patient_of_user: dict[str, str] = {}
    for key in ("nurse_profile", "doctor_profile", "patient_profile"):
        sh = parsed.sheet(key)
        if not sh:
            continue
        for r in sh.rows:
            p_oid = _oid(r.values.get("_id"))
            u_oid = _oid(r.values.get("user"))
            if p_oid and u_oid and u_oid != p_oid:
                profile_user[p_oid] = u_oid
    sh = parsed.sheet("patient_profile")
    if sh:
        for r in sh.rows:
            p_oid = _oid(r.values.get("_id"))
            u_oid = _oid(r.values.get("user"))
            if p_oid and u_oid and u_oid not in patient_of_user:
                # user column mein user id ho to seedha; profile id ho to
                # profile_user se user nikal kar map banao
                if file_ids.get(u_oid) == "user":
                    patient_of_user[u_oid] = p_oid
                elif u_oid in profile_user:
                    patient_of_user[profile_user[u_oid]] = p_oid

    # decisions (cascade)
    user_dec: dict[str, tuple[str, str]] = {}     # oid -> (action, reason)
    patient_dec: dict[str, tuple[str, str]] = {}  # oid -> (action, reason)
    merged_ids: dict[str, Any] = {}               # user oid -> live User.id

    selected = selected if selected is not None else {
        d.name for d in detections if d.default_selected
    }

    for det in detections:
        key = det.name.strip().lower()
        sh = parsed.sheet(det.name)
        if sh is None:
            continue

        # --- sheets we never plan ------------------------------
        if det.status != STATUS_MATCHED:
            plan.sheet_plans.append(SheetPlan(
                name=det.name, status=det.status, entity=det.entity,
                group=det.group, note=det.skip_reason,
                rows=[],
            ))
            continue

        if det.group == GROUP_BILLING and not (billing_enabled and payments_enabled):
            plan.sheet_plans.append(SheetPlan(
                name=det.name, status=det.status, entity=det.entity,
                group=det.group,
                note="Skipped: billing/payments module is disabled",
            ))
            continue

        if det.name not in selected:
            plan.sheet_plans.append(SheetPlan(
                name=det.name, status=det.status, entity=det.entity,
                group=det.group, note="Unticked by admin",
            ))
            continue

        sp = SheetPlan(name=det.name, status=det.status,
                       entity=det.entity, group=det.group)
        plan.sheet_plans.append(sp)

        if det.missing_columns:
            sp.note = ("missing columns: " + ", ".join(det.missing_columns))

        try:
            idx = (file_ids, profile_user, patient_of_user)
            if key == "user":
                _plan_users(sh, sp, user_dec, file_ids, merged_ids)
            elif key == "patient_profile":
                _plan_patients(sh, sp, user_dec, patient_dec, idx,
                               include_closed, today, merged_ids)
            elif key in ("nurse_profile", "doctor_profile"):
                _plan_simple_profile(sh, sp, key, user_dec, idx)
            elif key == "nurse_duty":
                _plan_duties(sh, sp, user_dec, patient_dec, idx)
            elif key in ("nurse_attendance", "nurse_consent", "nurse_salary"):
                _plan_nurse_refs(sh, sp, key, user_dec, idx)
            elif key == "nurse_visit":
                _plan_visit(sh, sp, user_dec, patient_dec, idx)
            elif key in ("patient_vitals", "patient_daily_note",
                         "patient_medication"):
                _plan_patient_refs(sh, sp, key, patient_dec, idx)
            elif key == "notification":
                _plan_user_refs(sh, sp, key, user_dec, idx)
            elif key in ("all_payments_history", "user_joining_fees"):
                _plan_user_refs(sh, sp, key, user_dec, idx)
            elif key == "patient_bill":
                _plan_bills(sh, sp, patient_dec, idx)
            elif key == "lead":
                _plan_leads(sh, sp)
            elif key == "hospital_model":
                _plan_plain(sh, sp)
            elif key == "equipment_table":
                _plan_equipment(sh, sp)
            elif key == "site_settings":
                _plan_plain(sh, sp)
            else:
                _plan_plain(sh, sp)
        except Exception as exc:  # pragma: no cover - safety net
            sp.rows.append(RowResult(
                sheet=det.name, row_number=0, action=ACTION_ERROR,
                error=f"plan failed: {type(exc).__name__}",
            ))

    # global notes
    if not include_closed:
        plan.notes.append(
            "Include closed patients OFF — closed patients aur unke "
            "dependants skip ho rahe hain."
        )
    if not (billing_enabled and payments_enabled):
        plan.notes.append("Billing/payments sheets disabled module ki wajah "
                          "se skip hain.")
    return plan


# ---------------------------------------------------------------- per-sheet
def _base_row(sheet: str, r, legacy_id: str) -> RowResult:
    return RowResult(
        sheet=sheet, row_number=r.row_number, action=ACTION_CREATE,
        legacy_id=legacy_id,
        display=clean.mask_row(dict(r.values)),
    )


def _warn(rr: RowResult, msg: str) -> None:
    if msg not in rr.warnings:
        rr.warnings.append(msg)


def _warn_missing_docs(rr: RowResult, values: dict[str, Any]) -> None:
    """Path strings -> uploads/ me file hai? Missing = warning (import chalta)."""
    from pathlib import Path

    upload_root = Path(__file__).resolve().parents[3] / "app" / "uploads"
    candidates: list[str] = []

    def _collect(v: Any) -> None:
        if isinstance(v, str) and v.strip().startswith("/uploads/"):
            candidates.append(v.strip())
        elif isinstance(v, list):
            for x in v:
                _collect(x)

    for key in ("aadhaar_front", "aadhaar_back", "profile_photo",
                "digital_signature", "qualification_docs", "experience_docs",
                "medical_docs", "police_docs", "documents"):
        _collect(values.get(key))
    missing = 0
    for path in candidates:
        rel = path[len("/uploads/"):]
        if not (upload_root / rel).exists():
            missing += 1
    if missing:
        _warn(rr, "Document file not found on this server")


def _plan_users(sh, sp, user_dec, file_ids, merged_ids) -> None:
    phone_seen: dict[str, int] = {}
    for r in sh.rows:
        v = r.values
        oid = _oid(v.get("_id")) or ""
        rr = _base_row("user", r, oid)
        sp.rows.append(rr)
        role = (clean.cell_str(v.get("role")) or "").upper()

        if role == "ADMIN":
            rr.action = ACTION_SKIP
            rr.reason = "Admin user — never import (Admin Management page)"
            user_dec[oid] = (ACTION_SKIP, rr.reason)
            continue
        if role not in ROLES_IMPORTED:
            rr.action = ACTION_SKIP
            rr.reason = f"Role '{role or '?'}' not imported"
            user_dec[oid] = (ACTION_SKIP, rr.reason)
            continue

        phone = clean.import_phone(v.get("phone"))
        if phone is None:
            rr.action = ACTION_ERROR
            rr.error = "Invalid phone (need 10 digits starting 6-9)"
            user_dec[oid] = (ACTION_ERROR, rr.error)
            continue
        rr.display["phone"] = phone

        if phone in phone_seen:
            rr.action = ACTION_SKIP
            rr.reason = (
                f"Duplicate phone, skipped (row {phone_seen[phone]} wins)"
            )
            user_dec[oid] = (ACTION_SKIP, rr.reason)
            continue

        if clean.looks_like_test_data(v):
            _warn(rr, "Looks like test data")

        try:
            cleaned = _clean_user(v, role, phone)
        except clean.CellError as e:
            rr.action = ACTION_ERROR
            rr.error = str(e)
            user_dec[oid] = (ACTION_ERROR, rr.error)
            continue

        phone_seen[phone] = r.row_number
        existing = User.objects(phone=phone).first()
        if existing is not None:
            rr.action = ACTION_MERGE
            rr.reason = f"Existing user (id {existing.id}) — blanks filled"
            cleaned["_existing_id"] = str(existing.id)
            merged_ids[oid] = existing.id
            user_dec[oid] = (ACTION_MERGE, rr.reason)
        else:
            user_dec[oid] = (ACTION_CREATE, "")
        rr.cleaned = cleaned


def _clean_user(v, role: str, phone: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "role": role,
        "phone": phone,
        "is_active": clean.cell_bool(v.get("is_active")),
        "name": clean.cell_str(v.get("name")),
        "father_name": clean.cell_str(v.get("father_name")),
        "email": clean.cell_str(v.get("email")),
        "token_version": 0,          # spec: OTP-login state
        "password_hash": None,       # no password in source
        "otp_code": None,
        "otp_expires": None,
    }
    if out["is_active"] is None:
        out["is_active"] = True
    # hospital ref (legacy id) — map importer karega
    hosp = _oid(v.get("hospital"))
    if hosp:
        out["hospital"] = hosp
    return out


def _plan_patients(sh, sp, user_dec, patient_dec, idx,
                   include_closed, today, merged_ids) -> None:
    for r in sh.rows:
        v = r.values
        oid = _oid(v.get("_id")) or ""
        rr = _base_row("patient_profile", r, oid)
        sp.rows.append(rr)

        u_resolved, bad = _user_ref(_oid(v.get("user")), user_dec, idx)
        if bad:
            rr.action = ACTION_ERROR
            rr.error = bad
            patient_dec[oid] = (ACTION_ERROR, rr.error)
            continue

        try:
            service_start = clean.cell_date(v.get("service_start"))
            service_end = clean.cell_date(v.get("service_end"))
        except clean.CellError as e:
            rr.action = ACTION_ERROR
            rr.error = str(e)
            patient_dec[oid] = (ACTION_ERROR, rr.error)
            continue

        closed = bool(service_end and service_end.date() <= today)
        if closed and not include_closed:
            rr.action = ACTION_SKIP
            rr.reason = "Closed patient — include switch OFF"
            patient_dec[oid] = (ACTION_SKIP, rr.reason)
            continue

        name = clean.cell_str(v.get("name"))
        if not name:
            _warn(rr, "Name missing")     # fake name KABHI nahi
        if closed:
            if service_start and service_end and service_end < service_start:
                _warn(rr, "service_end before service_start")
            elif not service_start:
                _warn(rr, "service_end without service_start")
        if clean.looks_like_test_data(v):
            _warn(rr, "Looks like test data")
        _warn_missing_docs(rr, v)

        try:
            cleaned = _clean_patient(v, service_start, service_end, closed)
            cleaned["user"] = u_resolved
        except clean.CellError as e:
            rr.action = ACTION_ERROR
            rr.error = str(e)
            patient_dec[oid] = (ACTION_ERROR, rr.error)
            continue

        # merge case: user already live hai -> unique(user) profile trap
        existing = None
        live_user = merged_ids.get(u_resolved or "")
        if live_user is not None:
            from app.models.patient import PatientProfile
            existing = PatientProfile.objects(user=live_user).first()

        if existing is not None:
            rr.action = ACTION_MERGE
            rr.reason = f"Existing profile (id {existing.id}) — blanks filled"
            cleaned["_existing_id"] = str(existing.id)
            patient_dec[oid] = (ACTION_MERGE, rr.reason)
        else:
            patient_dec[oid] = (ACTION_CREATE, "")
        rr.cleaned = cleaned
        rr.display["service_status"] = "Closed" if closed else "Active"


def _clean_patient(v, service_start, service_end, closed) -> dict[str, Any]:
    from app.models.patient import PATIENT_STATUSES
    out: dict[str, Any] = {
        "user": _oid(v.get("user")),
        "name": clean.cell_str(v.get("name")),
        "age": _age(v.get("age")),
        "gender": clean.cell_str(v.get("gender")),
        "address": clean.cell_str(v.get("address")),
        "diagnosis": clean.cell_str(v.get("diagnosis")),
        "service_start": service_start,
        "service_end": service_end,
        # derived (spec): service_end <= today -> CLOSED, warna OPEN
        # (BLOCKED source mein nahi — sirf yahan se set hota hai)
        "status": "CLOSED" if closed else "OPEN",
    }
    docs = clean.cell_json(v.get("documents"))
    if docs is not None:
        if not isinstance(docs, list):
            raise clean.CellError("documents: expected JSON list")
        out["documents"] = docs
    st = out["status"]
    if st not in PATIENT_STATUSES:  # pragma: no cover
        raise clean.CellError(f"unknown status '{st}'")
    return out


def _age(v) -> float | None:
    # spec: empty = blank ya text "None" — dono = null (age optional)
    if v is None:
        return None
    if isinstance(v, str):
        s = v.strip()
        if not s or s == "None":
            return None
        v = s
    try:
        return float(v)
    except (TypeError, ValueError):
        raise clean.CellError(f"invalid age '{str(v)[:10]}'")


def _resolve_user_oid(uoid, idx):
    """Spec rule 8: ref user id YA kisi bhi profile id ho sakta hai.
    Return: canonical user oid | None."""
    file_ids, profile_user, _ = idx
    if not uoid or not _hex24(uoid):
        return None
    sheet = file_ids.get(uoid)
    if sheet == "user":
        return uoid
    if sheet in ("nurse_profile", "doctor_profile", "patient_profile"):
        return profile_user.get(uoid)
    return None


def _resolve_patient_oid(poid, idx):
    """Patient ref: patient_profile id YA patient ka user id — dono chalein."""
    file_ids, _, patient_of_user = idx
    if not poid or not _hex24(poid):
        return None
    sheet = file_ids.get(poid)
    if sheet == "patient_profile":
        return poid
    if sheet == "user":
        return patient_of_user.get(poid)
    if sheet in ("nurse_profile", "doctor_profile"):
        # galat ref type — patient nahi
        return None
    return None


def _user_ref(uoid, user_dec, idx) -> tuple[str | None, str]:
    """(canonical_user_oid, error) — error empty = OK."""
    if not uoid or not _hex24(uoid):
        return None, "user reference missing/invalid"
    resolved = _resolve_user_oid(uoid, idx)
    if resolved is None:
        return None, f"user ref {uoid} not found in file"
    act, reason = user_dec.get(resolved,
                               (ACTION_ERROR, "user row not planned"))
    if act in (ACTION_ERROR, ACTION_SKIP):
        return None, f"user row not imported - {reason}"
    return resolved, ""


def _patient_ref(poid, patient_dec, idx) -> tuple[str | None, str]:
    if not poid or not _hex24(poid):
        return None, "patient reference missing/invalid"
    resolved = _resolve_patient_oid(poid, idx)
    if resolved is None:
        return None, f"patient ref {poid} not found in file"
    act, reason = patient_dec.get(resolved,
                                  (ACTION_ERROR, "patient row not planned"))
    if act in (ACTION_ERROR, ACTION_SKIP):
        return None, f"patient row not imported - {reason}"
    return resolved, ""


def _plan_simple_profile(sh, sp, key, user_dec, idx) -> None:
    for r in sh.rows:
        v = r.values
        oid = _oid(v.get("_id")) or ""
        rr = _base_row(key, r, oid)
        sp.rows.append(rr)
        u_resolved, bad = _user_ref(_oid(v.get("user")), user_dec, idx)
        if bad:
            rr.action = ACTION_ERROR
            rr.error = bad
            continue
        try:
            cleaned = _clean_profile_fields(key, v)
            cleaned["user"] = u_resolved
        except clean.CellError as e:
            rr.action = ACTION_ERROR
            rr.error = str(e)
            continue
        if clean.looks_like_test_data(v):
            _warn(rr, "Looks like test data")
        _warn_missing_docs(rr, v)
        rr.cleaned = cleaned


def _clean_profile_fields(key: str, v) -> dict[str, Any]:
    if key == "nurse_profile":
        out: dict[str, Any] = {
            "user": _oid(v.get("user")),
            "nurse_type": clean.cell_str(v.get("nurse_type")),
            # NOTE: NurseProfile model mein qualification/experience field
            # nahi hai (OQ) — workbook columns sirf "unexpected" dikhenge
            "aadhaar_front": clean.cell_str(v.get("aadhaar_front")),
            "aadhaar_back": clean.cell_str(v.get("aadhaar_back")),
            "aadhaar_number": clean.cell_str(v.get("aadhaar_number")),
            "aadhaar_verified": clean.cell_bool(v.get("aadhaar_verified"))
                or False,
            "qualification_docs": _str_list(v.get("qualification_docs")),
            "experience_docs": _str_list(v.get("experience_docs")),
            "medical_docs": _str_list(v.get("medical_docs")),
            "police_docs": _str_list(v.get("police_docs")),
            "profile_photo": clean.cell_str(v.get("profile_photo")),
            "digital_signature": clean.cell_str(v.get("digital_signature")),
            "digital_signature_verify":
                clean.cell_bool(v.get("digital_signature_verify")) or False,
            "verification_status":
                clean.cell_str(v.get("verification_status")) or "PENDING",
            "police_verification_status":
                clean.cell_str(v.get("police_verification_status"))
                or "PENDING",
            "created_by": clean.cell_str(v.get("created_by")) or "ADMIN",
        }
        bank = clean.cell_json(v.get("bank"))
        if isinstance(bank, dict):
            out["bank"] = bank
        return out
    # doctor_profile
    return {
        "user": _oid(v.get("user")),
        "specialization": clean.cell_str(v.get("specialization")),
        "qualification": clean.cell_str(v.get("qualification")),
        "experience": clean.cell_str(v.get("experience")),
    }


def _str_list(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, list):
        return [clean.cell_str(x) or "" for x in v]
    s = clean.cell_str(v)
    if not s:
        return []
    parsed = clean.cell_json(v)
    if isinstance(parsed, list):
        return [clean.cell_str(x) or "" for x in parsed]
    return [s]


def _plan_duties(sh, sp, user_dec, patient_dec, idx) -> None:
    for r in sh.rows:
        v = r.values
        oid = _oid(v.get("_id")) or ""
        rr = _base_row("nurse_duty", r, oid)
        sp.rows.append(rr)
        nurse_oid, bad = _user_ref(_oid(v.get("nurse")), user_dec, idx)
        if not bad:
            patient_oid, bad = _patient_ref(_oid(v.get("patient")),
                                            patient_dec, idx)
        else:
            patient_oid = None
        if bad:
            rr.action = ACTION_ERROR
            rr.error = bad
            continue
        try:
            cleaned = {
                "nurse": nurse_oid,
                "patient": patient_oid,
                "duty_type": _enum(v.get("duty_type"), DUTY_TYPES, "duty_type"),
                "shift": _enum(v.get("shift"), SHIFTS, "shift"),
                "care_role": _enum(v.get("care_role"), CARE_ROLES, "care_role"),
                "ward": clean.cell_str(v.get("ward")),
                "room_no": clean.cell_str(v.get("room_no")),
                "address": clean.cell_str(v.get("address")),
                "latitude": _float_or_none(v.get("latitude")),
                "longitude": _float_or_none(v.get("longitude")),
                "duty_start": clean.cell_date(v.get("duty_start")),
                "duty_end": clean.cell_date(v.get("duty_end")),
                "check_in": clean.cell_date(v.get("check_in")),
                "check_out": clean.cell_date(v.get("check_out")),
                "duration_days": clean.cell_int(v.get("duration_days")),
                "price_perday": clean.cell_int(v.get("price_perday")),
                "is_active": clean.cell_bool(v.get("is_active")),
            }
        except clean.CellError as e:
            rr.action = ACTION_ERROR
            rr.error = str(e)
            continue
        if cleaned["duty_start"] is None or cleaned["duty_end"] is None:
            rr.action = ACTION_ERROR
            rr.error = "duty_start/duty_end required"
            continue
        if cleaned["is_active"] is None:
            cleaned["is_active"] = True
        rr.cleaned = cleaned


def _float_or_none(v) -> float | None:
    # text "None" bhi null hai (old export) — sirf real numbers parse
    if v is None:
        return None
    if isinstance(v, str):
        s = v.strip()
        if not s or s == "None":
            return None
        v = s
    try:
        return float(v)
    except (TypeError, ValueError):
        raise clean.CellError(f"invalid number '{str(v)[:10]}'")


def _plan_nurse_refs(sh, sp, key, user_dec, idx) -> None:
    for r in sh.rows:
        v = r.values
        oid = _oid(v.get("_id")) or ""
        rr = _base_row(key, r, oid)
        sp.rows.append(rr)
        nurse_oid, bad = _user_ref(_oid(v.get("nurse")), user_dec, idx)
        if bad:
            rr.action = ACTION_ERROR
            rr.error = bad
            continue
        try:
            if key == "nurse_attendance":
                cleaned = _clean_attendance(v)
            elif key == "nurse_consent":
                cleaned = _clean_consent(v)
            else:
                cleaned = _clean_salary(v)
            cleaned["nurse"] = nurse_oid
        except clean.CellError as e:
            rr.action = ACTION_ERROR
            rr.error = str(e)
            continue
        rr.cleaned = cleaned


def _clean_attendance(v) -> dict[str, Any]:
    method = _enum(v.get("method"), ATTENDANCE_METHODS, "method")
    d = clean.cell_date(v.get("date"))
    if d is None:
        raise clean.CellError("date required")
    return {
        "nurse": _oid(v.get("nurse")),
        "date": d.date(),
        "latitude": _float_or_none(v.get("latitude")),
        "longitude": _float_or_none(v.get("longitude")),
        "accuracy": _float_or_none(v.get("accuracy")),
        "address": clean.cell_str(v.get("address")),
        "face_score": _float_or_none(v.get("face_score")),
        "method": method,
        "punch_in_at": clean.cell_date(v.get("punch_in_at")),
        "punch_out_at": clean.cell_date(v.get("punch_out_at")),
        "device_info": clean.cell_str(v.get("device_info")),
    }


def _clean_consent(v) -> dict[str, Any]:
    return {
        "nurse": _oid(v.get("nurse")),
        "shift_type": clean.cell_str(v.get("shift_type")),
        "duty_hours": _float_or_none(v.get("duty_hours")),
        "salary": clean.cell_int(v.get("salary")),
        "payment_mode": clean.cell_str(v.get("payment_mode")),
        "salary_date": clean.cell_str(v.get("salary_date")),
        "accepted_terms": clean.cell_bool(v.get("accepted_terms")) or False,
        "accepted_duty": clean.cell_bool(v.get("accepted_duty")) or False,
        "accepted_payment": clean.cell_bool(v.get("accepted_payment")) or False,
        "signature": clean.cell_str(v.get("signature")),
        "signed_at": clean.cell_date(v.get("signed_at")),
        "admin_verified": clean.cell_bool(v.get("admin_verified")) or False,
        "pdf_path": clean.cell_str(v.get("pdf_path")),
        "pdf_sha256": clean.cell_str(v.get("pdf_sha256")),
    }


def _clean_salary(v) -> dict[str, Any]:
    month = clean.cell_str(v.get("month"))
    if not month or len(month) != 7 or month[4] != "-":
        raise clean.CellError("month must be YYYY-MM")
    return {
        "nurse": _oid(v.get("nurse")),
        "month": month,
        "base": clean.cell_int(v.get("base")) or 0,
        "advance": clean.cell_int(v.get("advance")) or 0,
        "deductions": clean.cell_int(v.get("deductions")) or 0,
        "bonus": clean.cell_int(v.get("bonus")) or 0,
        "net": clean.cell_int(v.get("net")) or 0,
        "status": clean.cell_str(v.get("status")) or "PENDING",
        "payment_mode": clean.cell_str(v.get("payment_mode")),
        "payment_reference": clean.cell_str(v.get("payment_reference")),
    }


def _plan_visit(sh, sp, user_dec, patient_dec, idx) -> None:
    for r in sh.rows:
        v = r.values
        oid = _oid(v.get("_id")) or ""
        rr = _base_row("nurse_visit", r, oid)
        sp.rows.append(rr)
        nurse_oid, bad = _user_ref(_oid(v.get("nurse")), user_dec, idx)
        if not bad:
            patient_oid, bad = _patient_ref(_oid(v.get("patient")),
                                            patient_dec, idx)
        else:
            patient_oid = None
        if bad:
            rr.action = ACTION_ERROR
            rr.error = bad
            continue
        try:
            status = _enum(v.get("status"), VISIT_STATUSES, "status")
            cleaned = {
                "nurse": nurse_oid,
                "patient": patient_oid,
                "date": clean.cell_date(v.get("date")),
                "status": status or "ACTIVE",
                "note": clean.cell_str(v.get("note")),
                "started_at": clean.cell_date(v.get("started_at")),
                "completed_at": clean.cell_date(v.get("completed_at")),
            }
        except clean.CellError as e:
            rr.action = ACTION_ERROR
            rr.error = str(e)
            continue
        rr.cleaned = cleaned


def _plan_patient_refs(sh, sp, key, patient_dec, idx) -> None:
    for r in sh.rows:
        v = r.values
        oid = _oid(v.get("_id")) or ""
        rr = _base_row(key, r, oid)
        sp.rows.append(rr)
        patient_oid, bad = _patient_ref(_oid(v.get("patient")),
                                        patient_dec, idx)
        if bad:
            rr.action = ACTION_ERROR
            rr.error = bad
            continue
        try:
            if key == "patient_vitals":
                cleaned = _clean_vitals(v)
                cleaned["patient"] = patient_oid
            elif key == "patient_daily_note":
                content = clean.cell_str(v.get("content"))
                if not content:
                    raise clean.CellError("content required")
                cleaned = {
                    "patient": patient_oid,
                    "content": content,
                    "recorded_at": clean.cell_date(v.get("recorded_at")),
                    "recorded_by": _oid(v.get("recorded_by")),
                }
            else:
                name = clean.cell_str(v.get("medicine_name"))
                if not name:
                    raise clean.CellError("medicine_name required")
                cleaned = {
                    "patient": patient_oid,
                    "medicine_name": name,
                    "dosage": clean.cell_str(v.get("dosage")),
                    "frequency": clean.cell_str(v.get("frequency")),
                    "notes": clean.cell_str(v.get("notes")),
                    "prescribed_by": _oid(v.get("prescribed_by")),
                }
                if name.lower() == "yes":
                    _warn(rr, "Looks like test data")
        except clean.CellError as e:
            rr.action = ACTION_ERROR
            rr.error = str(e)
            continue
        rr.cleaned = cleaned


def _clean_vitals(v) -> dict[str, Any]:
    return {
        "patient": _oid(v.get("patient")),
        "bp": clean.cell_str(v.get("bp")),
        "pulse": _float_or_none(v.get("pulse")),
        "temperature": _float_or_none(v.get("temperature")),
        "spo2": _float_or_none(v.get("spo2")),
        "rbs": _float_or_none(v.get("rbs")),
        "bipap_ventilator": clean.cell_str(v.get("bipap_ventilator")),
        "iv_fluids": clean.cell_str(v.get("iv_fluids")),
        "suction": clean.cell_str(v.get("suction")),
        "feeding_tube": clean.cell_str(v.get("feeding_tube")),
        "vomit_aspirate": clean.cell_str(v.get("vomit_aspirate")),
        "urine": clean.cell_str(v.get("urine")),
        "stool": clean.cell_str(v.get("stool")),
        "other": clean.cell_str(v.get("other")),
        "recorded_at": clean.cell_date(v.get("recorded_at")),
        "recorded_by": _oid(v.get("recorded_by")),
    }


def _plan_user_refs(sh, sp, key, user_dec, idx) -> None:
    for r in sh.rows:
        v = r.values
        oid = _oid(v.get("_id")) or ""
        rr = _base_row(key, r, oid)
        sp.rows.append(rr)
        user_oid, bad = _user_ref(_oid(v.get("user")), user_dec, idx)
        if bad:
            rr.action = ACTION_ERROR
            rr.error = bad
            continue
        try:
            if key == "notification":
                title = clean.cell_str(v.get("title"))
                if not title:
                    raise clean.CellError("title required")
                data = clean.cell_json(v.get("data"))
                cleaned = {
                    "user": user_oid,
                    "title": title,
                    "body": clean.cell_str(v.get("body")),
                    "data": data if isinstance(data, dict) else {},
                    "is_read": clean.cell_bool(v.get("is_read")) or False,
                }
            elif key == "user_joining_fees":
                amount = clean.cell_int(v.get("amount"))
                if amount is None:
                    raise clean.CellError("amount required")
                cleaned = {
                    "user": user_oid,
                    "amount": amount,
                    "status": clean.cell_str(v.get("status")) or "CREATED",
                    "order_id": clean.cell_str(v.get("order_id")),
                    "payment_id": clean.cell_str(v.get("payment_id")),
                }
            else:  # all_payments_history
                amount = clean.cell_int(v.get("amount"))
                if amount is None:
                    raise clean.CellError("amount required")
                cleaned = {
                    "user": user_oid,
                    "purpose": clean.cell_str(v.get("purpose")),
                    "amount": amount,
                    "currency": clean.cell_str(v.get("currency")) or "INR",
                    "razorpay_order_id": clean.cell_str(
                        v.get("razorpay_order_id")),
                    "razorpay_payment_id": clean.cell_str(
                        v.get("razorpay_payment_id")),
                    "status": clean.cell_str(v.get("status")) or "CREATED",
                    "raw_webhook": clean.cell_str(v.get("raw_webhook")),
                    "bill": _oid(v.get("bill")),
                }
        except clean.CellError as e:
            rr.action = ACTION_ERROR
            rr.error = str(e)
            continue
        rr.cleaned = cleaned


def _plan_bills(sh, sp, patient_dec, idx) -> None:
    for r in sh.rows:
        v = r.values
        oid = _oid(v.get("_id")) or ""
        rr = _base_row("patient_bill", r, oid)
        sp.rows.append(rr)
        patient_oid, bad = _patient_ref(_oid(v.get("patient")),
                                        patient_dec, idx)
        if bad:
            rr.action = ACTION_ERROR
            rr.error = bad
            continue
        try:
            bill_no = clean.cell_str(v.get("bill_no"))
            if not bill_no:
                raise clean.CellError("bill_no required")
            status = _enum(v.get("status"), BILL_STATUSES, "status")
            items = clean.cell_json(v.get("items")) or []
            if not isinstance(items, list):
                raise clean.CellError("items: expected JSON list")
            cleaned = {
                "patient": patient_oid,
                "bill_no": bill_no,
                "period_from": _date_only(v.get("period_from")),
                "period_to": _date_only(v.get("period_to")),
                "items": items,
                "subtotal": clean.cell_int(v.get("subtotal")) or 0,
                "discount": clean.cell_int(v.get("discount")) or 0,
                "tax": clean.cell_int(v.get("tax")) or 0,
                "total": clean.cell_int(v.get("total")) or 0,
                "status": status or "DRAFT",
                "paid_at": clean.cell_date(v.get("paid_at")),
            }
        except clean.CellError as e:
            rr.action = ACTION_ERROR
            rr.error = str(e)
            continue
        rr.cleaned = cleaned


def _date_only(v):
    dt = clean.cell_date(v)
    return dt.date() if dt else None


def _plan_leads(sh, sp) -> None:
    for r in sh.rows:
        v = r.values
        oid = _oid(v.get("_id")) or ""
        rr = _base_row("lead", r, oid)
        sp.rows.append(rr)
        name = clean.cell_str(v.get("name"))
        if not name:
            rr.action = ACTION_ERROR
            rr.error = "name required"
            continue
        phone, alt = clean.split_lead_phones(v.get("phone"))
        if phone is None:
            rr.action = ACTION_ERROR
            rr.error = "no valid phone (10 digit, 6-9)"
            continue
        if alt:
            _warn(rr, f"Extra numbers moved to notes: {', '.join(alt)}")
        try:
            status = _enum(v.get("status"), LEAD_STATUSES, "status")
        except clean.CellError as e:
            rr.action = ACTION_ERROR
            rr.error = str(e)
            continue
        notes = clean.cell_str(v.get("notes")) or ""
        if alt:
            notes = (notes + " | alt_phones: " + ", ".join(alt)).strip(" |")
        if clean.looks_like_test_data(v):
            _warn(rr, "Looks like test data")
        rr.cleaned = {
            "name": name,
            "phone": phone,
            "source": clean.cell_str(v.get("source")),
            "status": status or "NEW",
            "notes": notes,
        }
        rr.display["phone"] = phone + (
            f" (+{len(alt)} more)" if alt else "")


def _plan_equipment(sh, sp) -> None:
    for r in sh.rows:
        v = r.values
        oid = _oid(v.get("_id")) or ""
        rr = _base_row("equipment_table", r, oid)
        sp.rows.append(rr)
        name = clean.cell_str(v.get("name"))
        if not name:
            rr.action = ACTION_ERROR
            rr.error = "name required"
            continue
        try:
            status = _enum(v.get("status"), EQUIPMENT_STATUSES, "status")
        except clean.CellError as e:
            rr.action = ACTION_ERROR
            rr.error = str(e)
            continue
        rr.cleaned = {
            "name": name,
            "category": clean.cell_str(v.get("category")),
            "asset_tag": clean.cell_str(v.get("asset_tag")),
            "status": status or "AVAILABLE",
            "location": clean.cell_str(v.get("location")),
        }


def _plan_plain(sh, sp) -> None:
    """hospital_model / site_settings — minimal validation."""
    for r in sh.rows:
        v = r.values
        oid = _oid(v.get("_id")) or ""
        rr = _base_row(sh.name, r, oid)
        sp.rows.append(rr)
        if sh.name.strip().lower() == "hospital_model":
            name = clean.cell_str(v.get("name"))
            if not name:
                rr.action = ACTION_ERROR
                rr.error = "name required"
                continue
            rr.cleaned = {
                "name": name,
                "address": clean.cell_str(v.get("address")),
                "phone": clean.cell_str(v.get("phone")),
                "email": clean.cell_str(v.get("email")),
                "is_active": clean.cell_bool(v.get("is_active")),
            }
            if rr.cleaned["is_active"] is None:
                rr.cleaned["is_active"] = True
        else:  # site_settings
            rr.cleaned = {
                "joining_fee_amount": clean.cell_int(
                    v.get("joining_fee_amount")) or 0,
                "company_name": clean.cell_str(v.get("company_name")),
                "company_address": clean.cell_str(v.get("company_address")),
                "company_phone": clean.cell_str(v.get("company_phone")),
                "company_email": clean.cell_str(v.get("company_email")),
                "about_html": clean.cell_str(v.get("about_html")),
                "terms_html": clean.cell_str(v.get("terms_html")),
                "privacy_html": clean.cell_str(v.get("privacy_html")),
            }
