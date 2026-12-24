"""Authorization scoping + response masking helpers.

Ye file Phase 2 ka security core hai:
- Nurse sirf apne ACTIVE NurseDuty wale patients dekh/sakta hai.
- Doctor sirf jinke saath uska DoctorVisit link hai.
- Patient/relative hamesha apna hi data.
- Masking: aadhaar sirf last-4, bank list endpoints mein kabhi nahi.
"""
import re
from typing import Any

from bson.errors import InvalidId
from fastapi import HTTPException

from app.models.doctor import DoctorVisit
from app.models.nurse import NurseDuty, NurseProfile
from app.models.patient import PatientProfile


# ---------------------------------------------------------------- masking
def mask_aadhaar(number: str | None) -> str | None:
    """Aadhaar number sirf last 4 dikhe — baaki XXXX. (rule: mask all but last 4)"""
    if not number:
        return number
    digits = re.sub(r"\D", "", number)
    if len(digits) <= 4:
        return "XXXX"
    return "XXXX" + digits[-4:]


def mask_account(account_number: str | None) -> str | None:
    if not account_number:
        return account_number
    if len(account_number) <= 4:
        return "XXXX"
    return "XXXX" + account_number[-4:]


def bank_out(bank) -> dict[str, Any] | None:
    """Detail-view ke liye — account number masked."""
    if bank is None:
        return None
    return {
        "account_holder_name": bank.account_holder_name,
        "bank_name": bank.bank_name,
        "branch_name": bank.branch_name,
        "account_number": mask_account(bank.account_number),
        "ifsc_code": bank.ifsc_code,
        "upi_id": bank.upi_id,
    }


# ---------------------------------------------------------------- patient lookup helpers
def _oid_or_none(patient_id: str):
    try:
        from bson import ObjectId

        return ObjectId(patient_id)
    except (InvalidId, TypeError):
        return None


def get_patient_or_404(patient_id: str) -> PatientProfile:
    oid = _oid_or_none(patient_id)
    profile = PatientProfile.objects(id=oid).first() if oid else None
    if profile is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    return profile


def nurse_active_patient_ids(nurse_user) -> set[str]:
    """Is nurse ke active duties wale patients ki ids."""
    duties = NurseDuty.objects(nurse=nurse_user, is_active=True)
    return {str(d.patient.id) for d in duties}


def get_assigned_patient_or_404(nurse_user, patient_id: str) -> PatientProfile:
    """Nurse ke liye: sirf assigned (active duty) patient — warna 404."""
    patient = get_patient_or_404(patient_id)
    if str(patient.id) not in nurse_active_patient_ids(nurse_user):
        # existence leak na ho isliye same 404
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient


def doctor_patient_ids(doctor_user) -> set[str]:
    """Doctor ke 'my-patients' — jinke saath visit link hai."""
    visits = DoctorVisit.objects(doctor=doctor_user)
    return {str(v.patient.id) for v in visits}


def get_doctor_patient_or_404(doctor_user, patient_id: str) -> PatientProfile:
    patient = get_patient_or_404(patient_id)
    if str(patient.id) not in doctor_patient_ids(doctor_user):
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient


def get_nurse_profile_or_404(user) -> NurseProfile:
    profile = NurseProfile.objects(user=user).first()
    if profile is None:
        raise HTTPException(status_code=404, detail="Nurse profile not found")
    return profile


# ---------------------------------------------------------------- output shaping
def patient_brief(p: PatientProfile) -> dict[str, Any]:
    """List endpoint — sirf safe fields (no documents, no user internals)."""
    return {
        "patient_id": str(p.id),
        "name": p.name,
        "age": p.age,
        "gender": p.gender,
        "diagnosis": p.diagnosis,
    }


def patient_profile_out(p: PatientProfile) -> dict[str, Any]:
    """Detail view (assigned nurse / patient / approved relative)."""
    return {
        "patient_id": str(p.id),
        "name": p.name,
        "age": p.age,
        "gender": p.gender,
        "address": p.address,
        "diagnosis": p.diagnosis,
        "father_husband": p.father_husband,
        "relative_number": p.relative_number,
        "alternative_number": p.alternative_number,
        "created_at": p.created_at,
        "updated_at": p.updated_at,
    }


def document_out(doc) -> dict[str, Any]:
    return {
        "doc_id": doc.doc_id,
        "title": doc.title,
        "file_url": doc.file_url,
        "uploaded_at": doc.uploaded_at,
    }


def vitals_out(v) -> dict[str, Any]:
    return {
        "id": str(v.id),
        "bp": v.bp,
        "pulse": v.pulse,
        "temperature": v.temperature,
        "spo2": v.spo2,
        "rbs": v.rbs,
        "bipap_ventilator": v.bipap_ventilator,
        "iv_fluids": v.iv_fluids,
        "suction": v.suction,
        "feeding_tube": v.feeding_tube,
        "vomit_aspirate": v.vomit_aspirate,
        "urine": v.urine,
        "stool": v.stool,
        "other": v.other,
        "recorded_at": v.recorded_at,
        "recorded_by": str(v.recorded_by.id) if v.recorded_by else None,
    }


def note_out(n) -> dict[str, Any]:
    return {
        "id": str(n.id),
        "content": n.content,
        "recorded_at": n.recorded_at,
        "recorded_by": str(n.recorded_by.id) if n.recorded_by else None,
    }


def medication_out(m) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "medicine_name": m.medicine_name,
        "dosage": m.dosage,
        "frequency": m.frequency,
        "notes": m.notes,
        "prescribed_by": str(m.prescribed_by.id) if m.prescribed_by else None,
        "created_at": m.created_at,
    }
