"""Admin panel routers (prefix /admin) — har group naya file add karega.

Group (a): auth + dashboard
Group (b): nurses (+ self_registered/blocked/caretaker)
Group (c): attendance + live map
Group (d): patients, doctors, staff, relatives
Group (e): salary, billing, payments
Group (f): baaki modules
"""
from fastapi import APIRouter, Depends

from app.routes.panel import attendance as _attendance
from app.routes.panel import consent as _consent
from app.routes.panel import content as _content
from app.routes.panel import exports as _exports
from app.routes.panel import hospital as _hospital
from app.routes.panel import imports as _imports
from app.routes.panel import notifications as _notifications
from app.routes.panel import ops_crud as _ops_crud
from app.routes.panel import ops_masters as _ops_masters
from app.routes.panel import sos as _sos
from app.routes.panel import visits as _visits
from app.routes.panel import auth as _auth
from app.routes.panel import billing as _billing
from app.routes.panel import dashboard as _dashboard
from app.routes.panel import doctors as _doctors
from app.routes.panel import nurses as _nurses
from app.routes.panel import patients as _patients
from app.routes.panel import payments as _payments
from app.routes.panel import relatives as _relatives
from app.routes.panel import salary as _salary
from app.routes.panel import search as _search
from app.routes.panel import staff as _staff
from app.routes.panel import users as _users
from app.services.panel_auth import csrf_guard

router = APIRouter(prefix="/admin", dependencies=[Depends(csrf_guard)])
router.include_router(_auth.router)
router.include_router(_dashboard.router)
router.include_router(_nurses.router)
router.include_router(_attendance.router)
router.include_router(_patients.router)
router.include_router(_doctors.router)
router.include_router(_staff.router)
router.include_router(_relatives.router)
router.include_router(_salary.router)
router.include_router(_billing.router)
router.include_router(_payments.router)
router.include_router(_users.router)
router.include_router(_hospital.router)
router.include_router(_content.router_about)
router.include_router(_content.router_settings)
router.include_router(_consent.router)
router.include_router(_sos.router)
router.include_router(_ops_crud.router_complaints)
router.include_router(_ops_crud.router_leads)
router.include_router(_ops_masters.router_equipment)
router.include_router(_ops_masters.router_medicine)
router.include_router(_notifications.router)
router.include_router(_exports.router)
router.include_router(_imports.router)
router.include_router(_visits.router)
router.include_router(_search.router)
