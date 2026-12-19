"""Data Import — sheet detection registry (stage a).

Har source sheet ka spec: kis model par import hogi, kaunsi columns
required/known hain, aur kabhi nahi import honi wali sheets.

Status (spec step 2):
  matched  — target model hai, import ho sakti hai
  no_model — existing model hi nahi (Open Question) — flag, never silently
  never    — spec: ADMIN/OTP/biometric/live-location/SOS kabhi nahi
  unknown  — naam match nahi hua -> "Ignored"
"""
from dataclasses import dataclass, field

from app.services.import_service.parser import ParsedWorkbook

# groups (default selection)
GROUP_CORE = "core"          # spec: default ticked
GROUP_BILLING = "billing"    # flags ADMIN_SHOW_BILLING/PAYMENTS ke peeche
GROUP_OPTIONAL = "optional"  # spec: default unticked
GROUP_NEVER = "never"

STATUS_MATCHED = "matched"
STATUS_NO_MODEL = "no_model"
STATUS_NEVER = "never"
STATUS_UNKNOWN = "unknown"

NEVER_REASON_BIOMETRIC = "Biometric data — nurse app se re-enroll"
NEVER_REASON_LIVE = "Runtime data — never import"
NEVER_REASON_OTP = "OTP secrets — never import"


@dataclass(frozen=True)
class SheetSpec:
    entity: str                       # model class (display); "" = no model
    group: str
    required_columns: frozenset[str]
    known_columns: frozenset[str] = frozenset()
    skip_reason: str = ""


# ---------------------------------------------------------------- registry
# known_columns = model fields (case-insensitive compare). missing = required
# headers mein nahi -> report INFO (fatal nahi, cleaning stage decide karega).
SHEET_SPECS: dict[str, SheetSpec] = {
    "user": SheetSpec(
        entity="User",
        group=GROUP_CORE,
        required_columns=frozenset({"_id", "role", "phone"}),
        known_columns=frozenset({
            "_id", "role", "phone", "name", "father_name", "email",
            "is_active", "hospital", "token_version", "otp_code",
            "otp_expires", "last_login", "deleted_at", "created_at",
            "updated_at", "admin_role_name", "admin_permissions",
            "password_hash",
        }),
    ),
    "patient_profile": SheetSpec(
        entity="PatientProfile",
        group=GROUP_CORE,
        required_columns=frozenset({"_id", "user"}),
        known_columns=frozenset({
            "_id", "user", "name", "age", "gender", "address", "diagnosis",
            "documents", "status", "service_start", "service_end",
            "created_at", "updated_at",
        }),
    ),
    "nurse_profile": SheetSpec(
        entity="NurseProfile",
        group=GROUP_CORE,
        required_columns=frozenset({"_id", "user"}),
        known_columns=frozenset({
            "_id", "user", "nurse_type",
            "aadhaar_front", "aadhaar_back", "aadhaar_number",
            "aadhaar_verified", "qualification_docs", "experience_docs",
            "medical_docs", "police_docs", "profile_photo",
            "digital_signature", "digital_signature_verify",
            "verification_status", "police_verification_status",
            "bank", "created_by", "created_at", "updated_at",
        }),
    ),
    "doctor_profile": SheetSpec(
        entity="DoctorProfile",
        group=GROUP_CORE,
        required_columns=frozenset({"_id", "user"}),
        known_columns=frozenset({
            "_id", "user", "specialization", "qualification", "experience",
            "created_at", "updated_at",
        }),
    ),
    "hospital_model": SheetSpec(
        entity="HospitalModel",
        group=GROUP_CORE,
        required_columns=frozenset({"_id"}),
        known_columns=frozenset({
            "_id", "name", "address", "phone", "email", "is_active",
            "created_at",
        }),
    ),
    "equipment_table": SheetSpec(
        entity="Equipment",
        group=GROUP_CORE,
        required_columns=frozenset({"_id"}),
        known_columns=frozenset({
            "_id", "name", "category", "asset_tag", "status", "location",
            "created_at", "updated_at",
        }),
    ),
    "lead": SheetSpec(
        entity="Lead",
        group=GROUP_CORE,
        required_columns=frozenset({"_id"}),
        known_columns=frozenset({
            "_id", "name", "phone", "source", "status", "notes",
            "created_at", "updated_at",
        }),
    ),
    "nurse_duty": SheetSpec(
        entity="NurseDuty",
        group=GROUP_CORE,
        required_columns=frozenset({"_id", "nurse", "patient"}),
        known_columns=frozenset({
            "_id", "nurse", "patient", "duty_type", "shift", "care_role",
            "ward", "room_no", "address", "latitude", "longitude",
            "duty_start", "duty_end", "check_in", "check_out",
            "duration_days", "price_perday", "is_active", "created_at",
        }),
    ),
    "nurse_attendance": SheetSpec(
        entity="NurseAttendance",
        group=GROUP_CORE,
        required_columns=frozenset({"_id", "nurse"}),
        known_columns=frozenset({
            "_id", "nurse", "date", "latitude", "longitude", "accuracy",
            "address", "face_score", "method", "punch_in_at",
            "punch_out_at", "device_info",
        }),
    ),
    "nurse_visit": SheetSpec(
        entity="NurseVisit",
        group=GROUP_CORE,
        required_columns=frozenset({"_id", "nurse", "patient"}),
        known_columns=frozenset({
            "_id", "nurse", "patient", "date", "status", "note",
            "started_at", "completed_at",
        }),
    ),
    "nurse_consent": SheetSpec(
        entity="NurseConsent",
        group=GROUP_CORE,
        required_columns=frozenset({"_id", "nurse"}),
        known_columns=frozenset({
            "_id", "nurse", "shift_type", "duty_hours", "salary",
            "payment_mode", "salary_date", "accepted_terms",
            "accepted_duty", "accepted_payment", "signature", "signed_at",
            "admin_verified", "pdf_path", "pdf_sha256", "created_at",
        }),
    ),
    "nurse_salary": SheetSpec(
        entity="NurseSalary",
        group=GROUP_CORE,
        required_columns=frozenset({"_id", "nurse"}),
        known_columns=frozenset({
            "_id", "nurse", "month", "base", "advance", "deduction",
            "net", "status", "notes", "created_at",
        }),
    ),
    "patient_vitals": SheetSpec(
        entity="PatientVitals",
        group=GROUP_CORE,
        required_columns=frozenset({"_id", "patient"}),
        known_columns=frozenset({
            "_id", "patient", "bp", "pulse", "temperature", "spo2", "rbs",
            "bipap_ventilator", "iv_fluids", "suction", "feeding_tube",
            "vomit_aspirate", "urine", "stool", "other", "recorded_at",
            "recorded_by",
        }),
    ),
    "patient_daily_note": SheetSpec(
        entity="PatientDailyNote",
        group=GROUP_CORE,
        required_columns=frozenset({"_id", "patient"}),
        known_columns=frozenset({
            "_id", "patient", "content", "recorded_at", "recorded_by",
        }),
    ),
    "patient_medication": SheetSpec(
        entity="PatientMedication",
        group=GROUP_CORE,
        required_columns=frozenset({"_id", "patient"}),
        known_columns=frozenset({
            "_id", "patient", "medicine_name", "dosage", "frequency",
            "notes", "prescribed_by", "created_at",
        }),
    ),
    "user_equipment_request": SheetSpec(
        entity="",  # NO model in this codebase — Open Question
        group=GROUP_CORE,
        required_columns=frozenset({"_id"}),
        skip_reason="No target model in this codebase (Open Question)",
    ),
    "notification": SheetSpec(
        entity="Notification",
        group=GROUP_OPTIONAL,
        required_columns=frozenset({"_id", "user"}),
        known_columns=frozenset({
            "_id", "user", "title", "body", "data", "is_read", "created_at",
        }),
    ),
    "patient_bill": SheetSpec(
        entity="PatientBill",
        group=GROUP_BILLING,
        required_columns=frozenset({"_id", "patient"}),
        known_columns=frozenset({
            "_id", "patient", "bill_no", "period_from", "period_to",
            "items", "subtotal", "discount", "tax", "total", "status",
            "paid_at", "created_by", "created_at", "updated_at",
        }),
    ),
    "patient_invoice": SheetSpec(
        entity="",  # PatientBill mein merge ho chuka hai — Open Question
        group=GROUP_BILLING,
        required_columns=frozenset({"_id"}),
        skip_reason="PatientInvoice is merged into PatientBill (Open Question)",
    ),
    "all_payments_history": SheetSpec(
        entity="AllPaymentsHistory",
        group=GROUP_BILLING,
        required_columns=frozenset({"_id", "user"}),
        known_columns=frozenset({
            "_id", "user", "purpose", "amount", "currency",
            "razorpay_order_id", "razorpay_payment_id", "status",
            "raw_webhook", "bill", "created_at", "updated_at",
        }),
    ),
    "user_joining_fees": SheetSpec(
        entity="UserJoiningFees",
        group=GROUP_BILLING,
        required_columns=frozenset({"_id", "user"}),
        known_columns=frozenset({
            "_id", "user", "amount", "status", "order_id", "payment_id",
            "created_at",
        }),
    ),
    "site_settings": SheetSpec(
        entity="SiteSettings",
        group=GROUP_OPTIONAL,
        required_columns=frozenset({"_id"}),
        known_columns=frozenset({
            "_id", "joining_fee_amount", "company_name", "company_address",
            "company_phone", "company_email", "about_html", "terms_html",
            "privacy_html", "updated_at",
        }),
    ),
    "about_us": SheetSpec(
        entity="",  # SiteSettings.about_html mein hi rehta hai — OQ
        group=GROUP_OPTIONAL,
        required_columns=frozenset({"_id"}),
        skip_reason="No AboutUs model in this codebase (Open Question)",
    ),
    "nurse_face_profiles": SheetSpec(
        entity="NurseFaceTemplate",
        group=GROUP_NEVER,
        required_columns=frozenset({"_id"}),
        skip_reason=NEVER_REASON_BIOMETRIC,
    ),
    "nurse_live_location": SheetSpec(
        entity="NurseLiveLocation",
        group=GROUP_NEVER,
        required_columns=frozenset({"_id"}),
        skip_reason=NEVER_REASON_LIVE,
    ),
    "pending_otp": SheetSpec(
        entity="",
        group=GROUP_NEVER,
        required_columns=frozenset({"_id"}),
        skip_reason=NEVER_REASON_OTP,
    ),
    "s_o_s_alert": SheetSpec(
        entity="SOSAlert",
        group=GROUP_NEVER,
        required_columns=frozenset({"_id"}),
        skip_reason=NEVER_REASON_LIVE,
    ),
}

# info sheets — naam se pehchano, kuch mat karo
IGNORED_SHEETS: dict[str, str] = {
    "readme": "Info sheet — not imported",
    "collection_summary": "Info sheet — not imported",
}


# ---------------------------------------------------------------- detection
@dataclass
class SheetDetection:
    name: str
    status: str                     # matched | no_model | never | unknown
    entity: str
    group: str
    row_count: int
    headers: list[str] = field(default_factory=list)
    missing_columns: list[str] = field(default_factory=list)
    unexpected_columns: list[str] = field(default_factory=list)
    skip_reason: str = ""
    default_selected: bool = False


def detect_sheets(parsed: ParsedWorkbook) -> list[SheetDetection]:
    """Har sheet ka status + missing/unexpected columns (report-only)."""
    out: list[SheetDetection] = []
    for sheet in parsed.sheets:
        key = sheet.name.strip().lower()
        headers_l = {h.strip().lower() for h in sheet.headers}

        if key in IGNORED_SHEETS:
            out.append(SheetDetection(
                name=sheet.name,
                status=STATUS_UNKNOWN,
                entity="",
                group=GROUP_NEVER,
                row_count=sheet.row_count,
                headers=list(sheet.headers),
                skip_reason=IGNORED_SHEETS[key],
            ))
            continue

        spec = SHEET_SPECS.get(key)
        if spec is None:
            out.append(SheetDetection(
                name=sheet.name,
                status=STATUS_UNKNOWN,
                entity="",
                group=GROUP_NEVER,
                row_count=sheet.row_count,
                headers=list(sheet.headers),
                skip_reason="Sheet name recognise nahi hua — Ignored",
            ))
            continue

        missing = sorted(
            c for c in spec.required_columns if c.lower() not in headers_l
        )
        if spec.known_columns:
            known_l = {c.lower() for c in spec.known_columns}
            unexpected = sorted(
                h for h in sheet.headers
                if h.strip().lower() not in known_l
            )
        else:
            unexpected = []

        if spec.group == GROUP_NEVER:
            status = STATUS_NEVER
        elif not spec.entity:
            status = STATUS_NO_MODEL
        else:
            status = STATUS_MATCHED

        out.append(SheetDetection(
            name=sheet.name,
            status=status,
            entity=spec.entity,
            group=spec.group,
            row_count=sheet.row_count,
            headers=list(sheet.headers),
            missing_columns=missing,
            unexpected_columns=unexpected,
            skip_reason=spec.skip_reason,
            # spec default ticked: core group (no_model bhi ticked rehta
            # hai — warning ke saath; never/optional nahi)
            default_selected=(spec.group == GROUP_CORE),
        ))
    return out
