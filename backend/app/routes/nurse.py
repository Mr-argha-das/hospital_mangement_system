"""Nurse routes (prefix /nurse) — role NURSE; self-signup PUBLIC.

Saari business logic `services/nurse_service.py` + `services/access_service.py` mein;
router sirf guards + HTTP shaping. MongoEngine synchronous -> saare endpoints plain `def`.
"""
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.core.dependencies import require_roles
from app.models.nurse import NurseConsent
from app.models.patient import PatientDailyNote, PatientMedication, PatientVitals
from app.models.user import Role, User
from app.schemas.nurse import (
    AdvanceRequest,
    ConsentSign,
    LocationUpdate,
    NurseSelfSignup,
    NurseSelfSignupUpdate,
    VisitCreate,
)
from app.schemas.patient import MedicationCreate, NoteCreate, VitalsCreate
from app.services import nurse_service as svc
from app.services.access_service import (
    get_assigned_patient_or_404,
    get_nurse_profile_or_404,
    mask_aadhaar,
    medication_out,
    note_out,
    patient_brief,
    patient_profile_out,
    bank_out,
    vitals_out,
)

router = APIRouter(prefix="/nurse", tags=["nurse"])


@router.post("/documents/upload")
async def upload_nurse_document(
    file: UploadFile = File(...),
    user: User = Depends(require_roles(Role.NURSE)),
) -> dict:
    """Store a nurse document privately; only authenticated nurses can upload."""
    from pathlib import Path

    from app.services.document_service import store_private_nurse_document

    reference = store_private_nurse_document(file)
    return {"file_url": reference, "filename": Path(file.filename or "document").name}

# NOTE: yahan plain function (Depends instance NAHI) — routes `Depends(nurse_only)` use karte hain
nurse_only = require_roles(Role.NURSE)


# ---------------------------------------------------------------- self-signup (public)
@router.post("/self-signup", status_code=201)
def self_signup(payload: NurseSelfSignup) -> dict:
    """Public multi-step signup — User + NurseProfile (status PENDING).
    Duplicate phone -> 409. PHASE 4 TODO: Aadhaar KYC hook yahan aayega."""
    user = svc.self_signup(payload)
    return {"detail": "Signup submitted for verification", "user_id": str(user.id)}


@router.get("/self-signup/me")
def self_signup_me(user: User = Depends(nurse_only)) -> dict:
    """Apna profile — aadhaar_number MASKED (last 4), bank masked."""
    profile = get_nurse_profile_or_404(user)
    return {
        "user_id": str(user.id),
        "phone": user.phone,
        "name": user.name,
        "father_name": user.father_name,
        "email": user.email,
        "nurse_type": profile.nurse_type,
        "gender": profile.gender,
        "permanent_address": profile.permanent_address,
        "alternative_address": profile.alternative_address,
        "aadhaar_front": profile.aadhaar_front,
        "aadhaar_back": profile.aadhaar_back,
        "aadhaar_number": mask_aadhaar(profile.aadhaar_number),
        "aadhaar_verified": profile.aadhaar_verified,
        "qualification_docs": profile.qualification_docs,
        "experience_docs": profile.experience_docs,
        "medical_docs": profile.medical_docs,
        "police_docs": profile.police_docs,
        "profile_photo": profile.profile_photo,
        "digital_signature_verify": profile.digital_signature_verify,
        "verification_status": profile.verification_status,
        "police_verification_status": profile.police_verification_status,
        "bank": bank_out(profile.bank),
        "created_by": profile.created_by,
        "created_at": profile.created_at,
    }


@router.put("/self-signup/update")
def self_signup_update(
    payload: NurseSelfSignupUpdate,
    user: User = Depends(nurse_only),
) -> dict:
    """Partial update — admin-set fields (verification_status, aadhaar_verified,
    digital_signature_verify) schema mein hi nahi, kabhi change nahi honge."""
    profile = svc.update_self_signup(user, payload)
    return {"detail": "Profile updated", "verification_status": profile.verification_status}


# ---------------------------------------------------------------- consent
@router.get("/consent/status")
def consent_status(user: User = Depends(nurse_only)) -> dict:
    return svc.consent_status(user)


@router.post("/consent/sign")
def consent_sign(payload: ConsentSign, user: User = Depends(nurse_only)) -> dict:
    """Signature image store + profile.digital_signature + consent PDF
    (uploads/consents/ mein reportlab se, sha256 ke saath)."""
    consent = svc.sign_consent(user, payload)
    return {
        "detail": "Consent signed",
        "signed_at": consent.signed_at,
        "admin_verified": consent.admin_verified,
        "pdf_path": consent.pdf_path,
        "pdf_sha256": consent.pdf_sha256,
    }


@router.get("/consent/pdf")
def consent_pdf(user: User = Depends(nurse_only)):
    """Signed consent PDF — sirf apni. File missing ho to dobara generate."""
    from pathlib import Path

    from fastapi import Response

    consent = NurseConsent.objects(nurse=user).first()
    if consent is None or not consent.signed_at:
        raise HTTPException(status_code=404, detail="No signed consent")

    app_root = Path(__file__).resolve().parents[1]  # backend/app
    path = app_root / consent.pdf_path if consent.pdf_path else None
    if path is None or not path.exists():
        svc._generate_consent_pdf(consent)          # regenerate
        path = app_root / consent.pdf_path
        if path is None or not path.exists():       # pragma: no cover
            raise HTTPException(status_code=500, detail="Consent PDF unavailable")
    return Response(
        content=path.read_bytes(),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="consent-{user.phone}.pdf"'
        },
    )


# ---------------------------------------------------------------- duty
@router.get("/duty/current")
def duty_current(user: User = Depends(nurse_only)) -> dict:
    return {"duty": svc.duty_out(svc.current_duty(user))}


@router.get("/duty/status")
def duty_status(user: User = Depends(nurse_only)) -> dict:
    return svc.duty_status(user)


@router.post("/duty/check-in")
def duty_check_in(user: User = Depends(nurse_only)) -> dict:
    """Gates: APPROVED verification + verified signature + active duty + no double.
    PHASE 3 TODO: face match + GPS accuracy punch isi endpoint mein aayega."""
    duty = svc.check_in(user)
    return {"detail": "Checked in", "duty": svc.duty_out(duty)}


@router.post("/duty/check-out")
def duty_check_out(user: User = Depends(nurse_only)) -> dict:
    duty = svc.check_out(user)
    return {"detail": "Checked out", "duty": svc.duty_out(duty)}


# ---------------------------------------------------------------- visits
@router.post("/visit", status_code=201)
def visit_create(payload: VisitCreate, user: User = Depends(nurse_only)) -> dict:
    """Nayi visit sirf assigned patient par; ek time par ek ACTIVE visit."""
    visit = svc.create_visit(user, payload.patient_id, payload.note)
    return {"detail": "Visit started", "visit": svc.visit_out(visit)}


@router.post("/visits/{visit_id}/complete")
def visit_complete(visit_id: str, user: User = Depends(nurse_only)) -> dict:
    visit = svc.complete_visit(user, visit_id)
    return {"detail": "Visit completed", "visit": svc.visit_out(visit)}


@router.get("/visits")
def visit_list(user: User = Depends(nurse_only)) -> dict:
    visits = svc.NurseVisit.objects(nurse=user).order_by("-date").limit(100)
    return {"visits": [svc.visit_out(v) for v in visits]}


# ---------------------------------------------------------------- location
@router.post("/location/update")
def location_update(payload: LocationUpdate, user: User = Depends(nurse_only)) -> dict:
    """Phase 3 rules: sirf checked-in nurse, accuracy<=1000m, 20s throttle."""
    return svc.update_location(user, payload.latitude, payload.longitude, payload.accuracy)


# ---------------------------------------------------------------- patients (assigned only)
@router.get("/patients")
def patients_list(user: User = Depends(nurse_only)) -> dict:
    """Sirf active-duty wale patients — list endpoint: no aadhaar/bank/docs."""
    from app.models.patient import PatientProfile
    from app.services.access_service import nurse_active_patient_ids

    ids = nurse_active_patient_ids(user)
    profiles = PatientProfile.objects(id__in=ids) if ids else []
    return {"patients": [patient_brief(p) for p in profiles]}


@router.get("/patients/{patient_id}")
def patient_detail(patient_id: str, user: User = Depends(nurse_only)) -> dict:
    patient = get_assigned_patient_or_404(user, patient_id)  # unassigned -> 404
    return {"patient": patient_profile_out(patient)}


@router.post("/patients/{patient_id}/notes", status_code=201)
def note_create(
    patient_id: str, payload: NoteCreate, user: User = Depends(nurse_only)
) -> dict:
    patient = get_assigned_patient_or_404(user, patient_id)
    note = PatientDailyNote(patient=patient, content=payload.content, recorded_by=user).save()
    return {"detail": "Note added", "note": note_out(note)}


@router.get("/patients/{patient_id}/notes")
def note_list(patient_id: str, user: User = Depends(nurse_only)) -> dict:
    patient = get_assigned_patient_or_404(user, patient_id)
    notes = PatientDailyNote.objects(patient=patient).order_by("-recorded_at").limit(200)
    return {"notes": [note_out(n) for n in notes]}


@router.post("/patients/{patient_id}/vitals", status_code=201)
def vitals_create(
    patient_id: str, payload: VitalsCreate, user: User = Depends(nurse_only)
) -> dict:
    patient = get_assigned_patient_or_404(user, patient_id)
    v = PatientVitals(patient=patient, recorded_by=user, **payload.model_dump()).save()
    return {"detail": "Vitals recorded", "vitals": vitals_out(v)}


@router.get("/patients/{patient_id}/vitals")
def vitals_list(patient_id: str, user: User = Depends(nurse_only)) -> dict:
    patient = get_assigned_patient_or_404(user, patient_id)
    items = PatientVitals.objects(patient=patient).order_by("-recorded_at").limit(200)
    return {"vitals": [vitals_out(v) for v in items]}


@router.post("/patients/{patient_id}/medications", status_code=201)
def medication_create(
    patient_id: str, payload: MedicationCreate, user: User = Depends(nurse_only)
) -> dict:
    patient = get_assigned_patient_or_404(user, patient_id)
    m = PatientMedication(
        patient=patient, prescribed_by=user, **payload.model_dump()
    ).save()
    return {"detail": "Medication added", "medication": medication_out(m)}


@router.get("/patients/{patient_id}/medications")
def medication_list(patient_id: str, user: User = Depends(nurse_only)) -> dict:
    patient = get_assigned_patient_or_404(user, patient_id)
    items = PatientMedication.objects(patient=patient).order_by("-created_at").limit(200)
    return {"medications": [medication_out(m) for m in items]}


# ---------------------------------------------------------------- salary
@router.get("/salary/my")
def salary_my(user: User = Depends(nurse_only)) -> dict:
    from app.models.nurse import NurseSalary

    rows = NurseSalary.objects(nurse=user).order_by("-month").limit(24)
    return {"salaries": [svc.salary_out(s) for s in rows]}


@router.post("/salary/advance-request")
def salary_advance_request(
    payload: AdvanceRequest, user: User = Depends(nurse_only)
) -> dict:
    """PHASE 4/5 TODO: admin approval + payment flow.
    PHASE 4: payslip PDF bhi isi module se."""
    salary = svc.advance_request(user, payload.amount)
    return {"detail": "Advance requested", "salary": svc.salary_out(salary)}
