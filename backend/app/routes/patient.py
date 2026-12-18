"""Patient routes (prefix /patient) — role PATIENT.
Patient HAMESHA apna hi data padhta hai — har query current user se scoped."""
from fastapi import APIRouter, Depends, HTTPException

from app.core.dependencies import require_roles
from app.models.patient import (
    PatientDailyNote,
    PatientMedication,
    PatientProfile,
    PatientVitals,
)
from app.models.user import Role, User
from app.schemas.patient import DocumentCreate, DocumentUpdate, PatientProfileUpdate
from app.services.access_service import (
    document_out,
    medication_out,
    note_out,
    patient_profile_out,
    vitals_out,
)
from app.services.nurse_service import utcnow

router = APIRouter(prefix="/patient", tags=["patient"])

patient_only = Depends(require_roles(Role.PATIENT))


def _my_profile(user: User, create: bool = True) -> PatientProfile:
    """Apna profile — missing ho to lazy-create (patient login ke baad turant available)."""
    profile = PatientProfile.objects(user=user).first()
    if profile is None:
        if not create:
            raise HTTPException(status_code=404, detail="Profile not found")
        profile = PatientProfile(user=user, name=user.name).save()
    return profile


# ---------------------------------------------------------------- profile
@router.get("/profile/view")
def profile_view(user: User = patient_only) -> dict:
    return {"profile": patient_profile_out(_my_profile(user))}


@router.put("/profile/update")
def profile_update(payload: PatientProfileUpdate, user: User = patient_only) -> dict:
    profile = _my_profile(user)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(profile, key, value)
    profile.updated_at = utcnow()
    profile.save()
    return {"detail": "Profile updated", "profile": patient_profile_out(profile)}


# ---------------------------------------------------------------- history (apna hi data)
@router.get("/vitals/history")
def vitals_history(user: User = patient_only) -> dict:
    profile = _my_profile(user, create=False) if PatientProfile.objects(user=user).first() else None
    if profile is None:
        return {"vitals": []}
    items = PatientVitals.objects(patient=profile).order_by("-recorded_at").limit(200)
    return {"vitals": [vitals_out(v) for v in items]}


@router.get("/note/list")
def note_list(user: User = patient_only) -> dict:
    profile = PatientProfile.objects(user=user).first()
    if profile is None:
        return {"notes": []}
    notes = PatientDailyNote.objects(patient=profile).order_by("-recorded_at").limit(200)
    return {"notes": [note_out(n) for n in notes]}


@router.get("/medication/list")
def medication_list(user: User = patient_only) -> dict:
    profile = PatientProfile.objects(user=user).first()
    if profile is None:
        return {"medications": []}
    items = PatientMedication.objects(patient=profile).order_by("-created_at").limit(200)
    return {"medications": [medication_out(m) for m in items]}


# ---------------------------------------------------------------- documents CRUD (apne hi)
@router.get("/me/documents")
def document_list(user: User = patient_only) -> dict:
    profile = _my_profile(user)
    return {"documents": [document_out(d) for d in profile.documents]}


@router.post("/me/documents", status_code=201)
def document_create(payload: DocumentCreate, user: User = patient_only) -> dict:
    profile = _my_profile(user)
    from app.models.patient import PatientDocument

    doc = PatientDocument(title=payload.title, file_url=payload.file_url)
    profile.documents.append(doc)
    profile.updated_at = utcnow()
    profile.save()
    return {"detail": "Document added", "document": document_out(doc)}


@router.put("/me/documents/{doc_id}")
def document_update(
    doc_id: str, payload: DocumentUpdate, user: User = patient_only
) -> dict:
    profile = _my_profile(user)
    doc = next((d for d in profile.documents if d.doc_id == doc_id), None)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if payload.title is not None:
        doc.title = payload.title
    if payload.file_url is not None:
        doc.file_url = payload.file_url
    profile.updated_at = utcnow()
    profile.save()
    return {"detail": "Document updated", "document": document_out(doc)}


@router.delete("/me/documents/{doc_id}")
def document_delete(doc_id: str, user: User = patient_only) -> dict:
    profile = _my_profile(user)
    before = len(profile.documents)
    profile.documents = [d for d in profile.documents if d.doc_id != doc_id]
    if len(profile.documents) == before:
        raise HTTPException(status_code=404, detail="Document not found")
    profile.updated_at = utcnow()
    profile.save()
    return {"detail": "Document deleted"}


# ---------------------------------------------------------------- assigned nurses
@router.get("/nurses/list")
def nurses_list(user: User = patient_only) -> dict:
    """Is patient ki active-duty nurses — sirf contact info,
    no aadhaar, no bank, no docs (list endpoint rule)."""
    from app.models.nurse import NurseDuty, NurseProfile

    profile = PatientProfile.objects(user=user).first()
    if profile is None:
        return {"nurses": []}
    duties = NurseDuty.objects(patient=profile, is_active=True)
    out = []
    seen = set()
    for duty in duties:
        if str(duty.nurse.id) in seen:
            continue
        seen.add(str(duty.nurse.id))
        nurse_user = duty.nurse
        np = NurseProfile.objects(user=nurse_user).first()
        out.append(
            {
                "user_id": str(nurse_user.id),
                "name": nurse_user.name,
                "phone": nurse_user.phone,
                "nurse_type": np.nurse_type if np else None,
                "verification_status": np.verification_status if np else None,
                "care_role": duty.care_role,
                "shift": duty.shift,
            }
        )
    return {"nurses": out}
