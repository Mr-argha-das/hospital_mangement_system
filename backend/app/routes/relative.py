"""Relative routes (prefix /relative) — role RELATIVE.
Rule: access request -> admin APPROVE (Phase 5) -> uske baad hi
sirf wahi sections dikhte hain jo `RelativeAccess.permissions` mein hain."""
from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.dependencies import require_roles
from app.models.patient import (
    RELATIVE_PERMISSIONS,
    PatientDailyNote,
    PatientMedication,
    PatientProfile,
    PatientVitals,
    RelativeAccess,
)
from app.models.user import Role, User
from app.schemas.relative import RelativeRequestAccess
from app.services.access_service import (
    document_out,
    get_patient_or_404,
    medication_out,
    note_out,
    patient_profile_out,
    vitals_out,
)

router = APIRouter(prefix="/relative", tags=["relative"])

relative_only = Depends(require_roles(Role.RELATIVE))


@router.post("/request-access", status_code=201)
def request_access(payload: RelativeRequestAccess, user: User = relative_only) -> dict:
    patient = get_patient_or_404(payload.patient_id)  # unknown -> 404
    existing = RelativeAccess.objects(relative=user, patient=patient).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Access request already exists")
    access = RelativeAccess(
        relative=user, patient=patient, permissions=payload.permissions
    ).save()
    # PHASE 4 TODO: admin ko FCM push bhejo nayi request par
    return {
        "detail": "Access request submitted (pending admin approval)",
        "access_id": str(access.id),
        "status": access.status,
        "permissions": access.permissions,
    }


@router.get("/patient-data")
def patient_data(
    access_id: str = Query(..., description="RelativeAccess id"),
    user: User = relative_only,
) -> dict:
    """Sirf APPROVED access + sirf permitted sections (strictly permission-scoped)."""
    try:
        access = RelativeAccess.objects(
            id=ObjectId(access_id), relative=user
        ).first()
    except (InvalidId, TypeError):
        access = None
    if access is None:
        # kisi aur ya galat id ki access dikhai nahi
        raise HTTPException(status_code=404, detail="Access request not found")
    if access.status != "APPROVED":
        raise HTTPException(status_code=403, detail="Access not approved yet")

    patient = access.patient
    perms = set(access.permissions)
    out: dict = {
        "access": {
            "id": str(access.id),
            "status": access.status,
            "permissions": access.permissions,
            "patient_id": str(patient.id),
        }
    }

    if "profile" in perms:
        out["patient"] = patient_profile_out(patient)
    if "vitals" in perms:
        items = PatientVitals.objects(patient=patient).order_by("-recorded_at").limit(200)
        out["vitals"] = [vitals_out(v) for v in items]
    if "notes" in perms:
        items = PatientDailyNote.objects(patient=patient).order_by("-recorded_at").limit(200)
        out["notes"] = [note_out(n) for n in items]
    if "medications" in perms:
        items = PatientMedication.objects(patient=patient).order_by("-created_at").limit(200)
        out["medications"] = [medication_out(m) for m in items]
    if "documents" in perms:
        out["documents"] = [document_out(d) for d in patient.documents]

    # jo section allowed nahi, wo key hi nahi (strictly limited)
    return out
