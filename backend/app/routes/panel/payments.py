"""Panel payments module: history with filters (status/purpose/q) + pagination,
joining-fee amount setting (₹ -> SiteSettings PAISE)."""
from fastapi import APIRouter, Depends, Request, Response

from app.models.user import User
from app.routes.panel._common import module_guard
from app.services import panel_finance_service as fin

router = APIRouter()


def _redirect(location: str, message: str, category: str = "success") -> Response:
    from fastapi.responses import RedirectResponse

    from app.services.panel_auth import set_flash

    resp = RedirectResponse(location, status_code=302)
    set_flash(resp, message, category)
    return resp


@router.get("/payments")
def payments_page(request: Request, user: User = Depends(module_guard)):
    from app.models.settings import get_site_settings
    from app.services.panel_render import render_panel

    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", fin.PAGE_SIZE_DEFAULT))
    except ValueError:
        page, page_size = 1, fin.PAGE_SIZE_DEFAULT
    status = request.query_params.get("status") or None
    purpose = request.query_params.get("purpose") or None
    q = request.query_params.get("q") or None
    rows, total = fin.list_payments(status, purpose, q, page, page_size)
    site = get_site_settings()
    return render_panel(
        request, "admin/payments/page.html",
        {
            "rows": rows, "total": total, "page": page, "page_size": page_size,
            "path": "/admin/payments",
            "status": status or "", "purpose": purpose or "", "q": q or "",
            "joining_fee": (site.joining_fee_amount or 0) / 100,
        },
        admin=user,
    )


@router.post("/payments/joining-fee")
async def joining_fee_update(request: Request, user: User = Depends(module_guard)):
    form = dict(await request.form())
    fin.set_joining_fee(user, request, form)   # ₹ -> PAISE + audit
    return _redirect("/admin/payments", "Joining fee updated")
