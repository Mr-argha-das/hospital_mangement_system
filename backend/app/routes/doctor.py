"""Doctor routes (prefix /doctor) — role DOCTOR.
Doctor sirf apne 'my-patients' (DoctorVisit link wale) patients dekh/prescribe kar sakta hai."""
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException

from app.core.dependencies import require_roles
from app.models.doctor import DoctorProfile, DoctorVisit
from app.models.ops import Medicine
from app.models.patient import PatientMedication, PatientProfile
from app.models.user import Role, User
from app.schemas.doctor import PrescribeRequest, VisitComplete, VisitStart, DoctorProfileUpdate
from app.services.access_service import (
    get_doctor_patient_or_404,
    get_patient_or_404,
    medication_out,
    patient_brief,
)
from app.services.nurse_service import utcnow

router = APIRouter(prefix="/doctor", tags=["doctor"])

doctor_only = Depends(require_roles(Role.DOCTOR))


def _my_profile(user: User) -> DoctorProfile:
    profile = DoctorProfile.objects(user=user).first()
    if profile is None:
        profile = DoctorProfile(user=user).save()  # lazy-create
    return profile


def _visit_or_404(visit_id: str, user: User) -> DoctorVisit:
    try:
        visit = DoctorVisit.objects(id=visit_id, doctor=user).first()
    except (InvalidId, TypeError):
        visit = None
    if visit is None:
        raise HTTPException(status_code=404, detail="Visit not found")
    return visit


# ---------------------------------------------------------------- profile
@router.get("/profile/me")
def profile_me(user: User = doctor_only) -> dict:
    p = _my_profile(user)
    return {
        "user_id": str(user.id),
        "phone": user.phone,
        "name": user.name,
        "email": user.email,
        "specialization": p.specialization,
        "qualification": p.qualification,
        "experience": p.experience,
        "hospital": user.hospital.name if user.hospital else None,
    }


@router.put("/profile/update")
def profile_update(payload: DoctorProfileUpdate, user: User = doctor_only) -> dict:
    p = _my_profile(user)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(p, key, value)
    p.updated_at = utcnow()
    p.save()
    return {"detail": "Profile updated"}


# ---------------------------------------------------------------- my-patients
@router.get("/my-patients")
def my_patients(user: User = doctor_only) -> dict:
    """Sirf jinke saath is doctor ka visit link hai."""
    from app.services.access_service import doctor_patient_ids

    ids = doctor_patient_ids(user)
    if not ids:
        return {"patients": []}
    profiles = PatientProfile.objects(id__in=ids)
    return {"patients": [patient_brief(p) for p in profiles]}


# ---------------------------------------------------------------- visits
@router.post("/visit/start", status_code=201)
def visit_start(payload: VisitStart, user: User = doctor_only) -> dict:
    # NOTE: pehla visit HI 'my-patients' ka link banata hai — isliye yahan
    # sirf patient ka exist hona zaruri hai. Aage (prescribe/history) link required.
    patient = get_patient_or_404(payload.patient_id)
    active = DoctorVisit.objects(doctor=user, status="ACTIVE").first()
    if active is not None:
        raise HTTPException(
            status_code=409, detail="An active visit already exists — complete it first"
        )
    visit = DoctorVisit(doctor=user, patient=patient).save()
    return {"detail": "Visit started", "visit_id": str(visit.id)}


@router.post("/visit/complete")
def visit_complete(payload: VisitComplete, user: User = doctor_only) -> dict:
    visit = _visit_or_404(payload.visit_id, user)
    if visit.status == "COMPLETED":
        raise HTTPException(status_code=409, detail="Visit already completed")
    visit.status = "COMPLETED"
    visit.completed_at = utcnow()
    visit.save()
    return {"detail": "Visit completed"}


@router.get("/visit/history/{patient_id}")
def visit_history(patient_id: str, user: User = doctor_only) -> dict:
    """History sirf tab jab iska us patient ke saath visit link ho."""
    patient = get_doctor_patient_or_404(user, patient_id)
    visits = DoctorVisit.objects(doctor=user, patient=patient).order_by("-started_at")
    return {
        "visits": [
            {
                "id": str(v.id),
                "status": v.status,
                "started_at": v.started_at,
                "completed_at": v.completed_at,
                "notes": v.notes,
            }
            for v in visits
        ]
    }


# ---------------------------------------------------------------- prescribe
@router.post("/prescribe", status_code=201)
def prescribe(payload: PrescribeRequest, user: User = doctor_only) -> dict:
    """Medicine master (medicine_id) ya free-text (medicine_name).
    Patient tabhi jab my-patients mein ho (visit link)."""
    from bson import ObjectId
    from bson.errors import InvalidId as BsonInvalidId

    patient = get_doctor_patient_or_404(user, payload.patient_id)

    created = []
    for item in payload.medications:
        medicine_name = item.medicine_name
        if item.medicine_id:
            try:
                med = Medicine.objects(id=ObjectId(item.medicine_id)).first()
            except (BsonInvalidId, TypeError):
                med = None
            if med is None:
                raise HTTPException(status_code=404, detail="Medicine not found")
            medicine_name = med.name  # master se canonical name
        entry = PatientMedication(
            patient=patient,
            medicine_name=medicine_name,
            dosage=item.dosage,
            frequency=item.frequency,
            notes=item.notes,
            prescribed_by=user,
        ).save()
        created.append(medication_out(entry))

    return {"detail": f"{len(created)} medication(s) prescribed", "medications": created}
