"""Panel consent module: nurse consent list (signed/verified filters),
admin verify/unverify, PDF preview (uploads/ proxy, traversal guard)."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.models.user import User
from app.routes.panel._common import module_guard
from app.services import panel_content_service as svc

router = APIRouter()


def _redirect(location: str, message: str, category: str = "success") -> Response:
    from fastapi.responses import RedirectResponse

    from app.services.panel_auth import set_flash

    resp = RedirectResponse(location, status_code=302)
    set_flash(resp, message, category)
    return resp


@router.get("/consent")
def consent_page(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", 25))
    except ValueError:
        page, page_size = 1, 25
    status = request.query_params.get("status") or None
    q = request.query_params.get("q") or None
    rows, total = svc.list_consents(status, q, page, page_size)
    for r in rows:
        r["cells"] = [r["nurse"], r["shift"], r["signed"],
                      "Verified" if r["verified"] else "Pending"]
        r["actions"] = []
        if r["verified"]:
            r["actions"].append({
                "label": "Unverify",
                "url": f"/admin/consent/{r['id']}/unverify",
                "method": "POST",
                "confirm": "Verification hata ni hai?",
            })
        else:
            r["actions"].append({
                "label": "Verify",
                "url": f"/admin/consent/{r['id']}/verify",
                "method": "POST",
                "confirm": "Is consent ko verify karein?",
            })
        if r["has_pdf"]:
            r["actions"].append({"label": "PDF", "url": f"/admin/consent/{r['id']}/pdf"})
    return render_panel(
        request, "admin/generic/page.html",
        {
            "title_text": f"Consents ({total})", "count": total,
            "columns": ["Nurse", "Shift", "Signed", "Status"],
            "rows": rows, "form": None,
            "filters": {"action": "/admin/consent", "fields": [
                {"name": "status", "label": "Status", "type": "select",
                 "value": status or "", "options": ["verified", "pending"]},
                {"name": "q", "label": "Search", "type": "text",
                 "value": q or "", "placeholder": "nurse phone / name"},
            ]},
            "path": "/admin/consent",
            "page": page, "page_size": page_size, "total": total,
        },
        admin=user,
    )


@router.post("/consent/{consent_id}/verify")
def consent_verify(
    request: Request, consent_id: str, user: User = Depends(module_guard),
):
    svc.verify_consent(user, request, consent_id, verified=True)
    return _redirect("/admin/consent", "Consent verified")


@router.post("/consent/{consent_id}/unverify")
def consent_unverify(
    request: Request, consent_id: str, user: User = Depends(module_guard),
):
    svc.verify_consent(user, request, consent_id, verified=False)
    return _redirect("/admin/consent", "Verification removed")


@router.get("/consent/{consent_id}/pdf")
def consent_pdf(consent_id: str, user: User = Depends(module_guard)) -> Response:
    """Admin-only PDF preview — uploads/ ke under hi serve (traversal guard)."""
    import mimetypes
    from pathlib import Path

    path = svc.consent_pdf_path(consent_id)
    media = mimetypes.guess_type(path)[0] or "application/pdf"
    return Response(
        content=Path(path).read_bytes(),
        media_type=media,
        headers={"Content-Disposition": 'inline; filename="consent.pdf"',
                 "X-Content-Type-Options": "nosniff"},
    )
