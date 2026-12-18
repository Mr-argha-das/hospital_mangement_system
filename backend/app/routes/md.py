"""Medicine master routes (prefix /md).
List/search: koi bhi logged-in role. Create/update: admin + 'medicine' permission."""
from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.dependencies import get_current_user, require_permission
from app.models.ops import Medicine
from app.models.user import User
from app.schemas.md import MedicineCreate, MedicineUpdate
from app.services.nurse_service import utcnow

router = APIRouter(prefix="/md", tags=["medicine"])


def _medicine_out(m: Medicine) -> dict:
    return {
        "id": str(m.id),
        "name": m.name,
        "generic_name": m.generic_name,
        "form": m.form,
        "strength": m.strength,
        "manufacturer": m.manufacturer,
        "is_active": m.is_active,
    }


def _get_or_404(medicine_id: str) -> Medicine:
    try:
        med = Medicine.objects(id=ObjectId(medicine_id)).first()
    except (InvalidId, TypeError):
        med = None
    if med is None:
        raise HTTPException(status_code=404, detail="Medicine not found")
    return med


@router.get("")
def medicine_list(
    q: str | None = Query(default=None, description="name/generic search"),
    user: User = Depends(get_current_user),
) -> dict:
    """Koi bhi logged-in role (nurse/doctor/patient/...) search kar sakta hai."""
    from mongoengine import Q

    query = Medicine.objects(is_active=True)
    if q:
        query = query.filter(Q(name__icontains=q) | Q(generic_name__icontains=q))
    items = query.order_by("name").limit(100)
    return {"medicines": [_medicine_out(m) for m in items]}


@router.post("", status_code=201)
def medicine_create(
    payload: MedicineCreate,
    user: User = Depends(require_permission("medicine")),
) -> dict:
    med = Medicine(**payload.model_dump()).save()
    return {"detail": "Medicine created", "medicine": _medicine_out(med)}


@router.put("/{medicine_id}")
def medicine_update(
    medicine_id: str,
    payload: MedicineUpdate,
    user: User = Depends(require_permission("medicine")),
) -> dict:
    med = _get_or_404(medicine_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(med, key, value)
    med.save()
    return {"detail": "Medicine updated", "medicine": _medicine_out(med)}
