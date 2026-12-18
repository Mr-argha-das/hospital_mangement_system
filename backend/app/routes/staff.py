"""Staff routes (prefix /staff) — role STAFF.
Apply khud karta hai (admin approval ka flow admin phase mein — open question)."""
from fastapi import APIRouter, Depends, HTTPException

from app.core.dependencies import require_roles
from app.models.staff import StaffProfile
from app.models.user import Role, User
from app.schemas.staff import StaffApply, StaffProfileUpdate
from app.services.nurse_service import utcnow

router = APIRouter(prefix="/staff", tags=["staff"])

staff_only = Depends(require_roles(Role.STAFF))


@router.post("/apply", status_code=201)
def apply(payload: StaffApply, user: User = staff_only) -> dict:
    if StaffProfile.objects(user=user).first() is not None:
        raise HTTPException(status_code=409, detail="Already applied")
    profile = StaffProfile(
        user=user,
        designation=payload.designation,
        department=payload.department,
    ).save()
    return {"detail": "Application submitted", "profile_id": str(profile.id)}


@router.get("/profile")
def profile(user: User = staff_only) -> dict:
    p = StaffProfile.objects(user=user).first()
    if p is None:
        raise HTTPException(status_code=404, detail="Not applied yet")
    return {
        "user_id": str(user.id),
        "phone": user.phone,
        "name": user.name,
        "designation": p.designation,
        "department": p.department,
        "created_at": p.created_at,
    }


@router.put("/profile")
def profile_update(payload: StaffProfileUpdate, user: User = staff_only) -> dict:
    p = StaffProfile.objects(user=user).first()
    if p is None:
        raise HTTPException(status_code=404, detail="Not applied yet")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(p, key, value)
    p.updated_at = utcnow()
    p.save()
    return {"detail": "Profile updated"}
