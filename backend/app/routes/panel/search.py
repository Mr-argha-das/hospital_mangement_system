"""Command palette JSON search — GET /admin/api/search?q=...

Nurses/patients/doctors ko naam ya phone se dhundhta hai (lightweight,
UI-layer support). Results usi admin ke permissions se filter hote hain:
jise nurses module nahi mila, usko nurse results nahi dikhte.
"""
from fastapi import APIRouter, Depends, Request
from mongoengine import Q

from app.core.permissions import has_permission
from app.models.user import Role, User
from app.routes.panel._common import panel_admin

router = APIRouter()

_LIMIT_PER_TYPE = 5


def _rows(matcher, role: Role, kind: str, label: str, url_prefix: str) -> list[dict]:
    out = []
    for u in User.objects(matcher, role=role).order_by("name").limit(_LIMIT_PER_TYPE):
        out.append(
            {
                "kind": kind,
                "label": u.name or u.phone,
                "sub": f"{label} · {u.phone}",
                "url": f"{url_prefix}/{u.id}",
            }
        )
    return out


@router.get("/api/search")
def admin_search(request: Request, q: str = "", user: User = Depends(panel_admin)):
    """Type-ahead search for the Ctrl+K palette. JSON only."""
    term = (q or "").strip()
    if len(term) < 2:
        return {"results": []}

    matcher = Q(name__icontains=term) | Q(phone__icontains=term)
    results: list[dict] = []

    if has_permission(user, "nurses"):
        results += _rows(matcher, Role.NURSE, "nurse", "Nurse", "/admin/nurses")
    if has_permission(user, "patients"):
        results += _rows(matcher, Role.PATIENT, "patient", "Patient", "/admin/patients")
    if has_permission(user, "doctors"):
        results += _rows(matcher, Role.DOCTOR, "doctor", "Doctor", "/admin/doctors")

    return {"results": results[:12]}
