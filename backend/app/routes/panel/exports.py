"""Panel exports: /admin/exports page + /admin/export/excel (openpyxl).
Excel formula-injection guard export_service ke andar hai (har string cell).
Path->module: /admin/export/excel -> exports (permission_map prefix)."""
from fastapi import APIRouter, Depends, Request, Response

from app.models.user import User
from app.routes.panel._common import module_guard

router = APIRouter()

KINDS = [
    ("nurses", "Nurses", "Sabhi nurse profiles"),
    ("attendance", "Attendance", "Punch rows (month filter optional)"),
    ("salary", "Salary", "Current month (PAISE columns)"),
    ("payments", "Payments", "Payment history (PAISE amount)"),
    ("patients", "Patients", "Sabhi patient profiles"),
]


@router.get("/exports")
def exports_page(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    return render_panel(
        request, "admin/exports/page.html",
        {"kinds": [{"key": k, "label": l, "hint": h} for k, l, h in KINDS]},
        admin=user,
    )


@router.get("/export/excel")
def export_excel(request: Request, user: User = Depends(module_guard)) -> Response:
    """kind=nurses|attendance|salary|payments|patients (+ month optional).
    Admin-only; har export AdminAuditLog mein."""
    from app.services import export_service
    from app.services.audit_service import log_audit

    kind = request.query_params.get("kind") or ""
    month = request.query_params.get("month") or None
    filename, data = export_service.build(kind, month)   # unknown -> 400
    log_audit(request, user, action="export", module="exports",
              target_id=kind, summary=f"Excel export: {filename}")
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument"
                   ".spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
