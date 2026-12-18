"""Face attendance routes (prefix /nurse) — role NURSE.

Router sirf guards + validation; saari logic `services/face_service.py` mein
(punch rules alag file mein — rule 2). Plain `def` = threadpool (rule 6).
"""
from fastapi import APIRouter, Depends, Query

from app.core.dependencies import require_roles
from app.models.user import Role, User
from app.schemas.face import FaceEnrollRequest, FacePunchRequest
from app.services import face_service

router = APIRouter(prefix="/nurse", tags=["nurse-face"])

nurse_dep = require_roles(Role.NURSE)  # plain function; Depends(nurse_dep) use hota hai


@router.get("/face/status")
def face_status(user: User = Depends(nurse_dep)) -> dict:
    """Enrollment status — embeddings KABHI return nahi (sirf count)."""
    return face_service.status(user)


@router.post("/face/enroll", status_code=200)
def face_enroll(payload: FaceEnrollRequest, user: User = Depends(nurse_dep)) -> dict:
    """Exactly 6 images (schema min/max = 6 -> kam/zyada 422).
    Embeddings consistent hone chahiye (ek hi insaan). Purana template overwrite.
    Raw photos STORE KABHI NAHI — sirf embeddings."""
    return face_service.enroll(user, payload.images)


@router.delete("/face/enroll")
def face_enroll_delete(user: User = Depends(nurse_dep)) -> dict:
    """Template hatao — punch se pehle dobara enroll zaruri."""
    return face_service.delete_enroll(user)


@router.post("/face/punch")
def face_punch(payload: FacePunchRequest, user: User = Depends(nurse_dep)) -> dict:
    """Face + GPS punch — 10 rules `face_service.punch` mein (fail-fast + logged).
    Response: {status, action, time, face_score, distance_m}."""
    return face_service.punch(user, payload)


@router.get("/face/history")
def face_history(
    month: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    user: User = Depends(nurse_dep),
) -> dict:
    """?month=YYYY-MM — attendance records + summary counts."""
    return face_service.history(user, month)
