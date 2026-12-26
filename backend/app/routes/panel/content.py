"""Panel content: About/Terms/Privacy HTML editor (save par sanitizer),
site settings (company details), audit-log viewer.
Path -> module: /admin/about* -> about, /admin/settings* -> settings."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.models.user import User
from app.routes.panel._common import module_guard

router_about = APIRouter()
router_settings = APIRouter()


def _redirect(location: str, message: str, category: str = "success") -> Response:
    from fastapi.responses import RedirectResponse

    from app.services.panel_auth import set_flash

    resp = RedirectResponse(location, status_code=302)
    set_flash(resp, message, category)
    return resp


# ---------------------------------------------------------------- about pages
@router_about.get("/about")
def about_page(request: Request, user: User = Depends(module_guard)):
    from app.models.settings import get_site_settings
    from app.services.panel_render import render_panel

    site = get_site_settings()
    form = {
        "heading": "About / Terms / Privacy (HTML — sanitized on save)",
        "action": "/admin/about/save",
        "submit": "Save pages",
        "fields": [
            {"name": "about", "label": "About HTML", "type": "textarea",
             "value": site.about_html, "rows": 10},
            {"name": "about_heading", "label": "About section heading",
             "value": site.about_heading, "placeholder": "About our care team"},
            {"name": "about_description", "label": "Client / team description", "type": "textarea",
             "value": site.about_description, "rows": 5,
             "hint": "A short introduction displayed alongside the image."},
            {"name": "about_image", "label": "Selfie or professional image", "type": "file",
             "accept": "image/png,image/jpeg,image/webp",
             "hint": "Upload a PNG, JPEG or WebP image (up to 3 MB)."},
            {"name": "terms", "label": "Patient / public Terms HTML", "type": "textarea",
             "value": site.terms_html, "rows": 10},
            {"name": "nurse_consent_terms_html",
             "label": "Nurse consent terms (shown before nurse e-signature)",
             "type": "richtext", "value": site.nurse_consent_terms_html or "",
             "hint": "Use the formatting toolbar to set headings, size, emphasis, lists and alignment."},
            {"name": "privacy", "label": "Privacy HTML", "type": "textarea",
             "value": site.privacy_html, "rows": 10},
        ],
        "values": {},
    }
    return render_panel(
        request, "admin/generic/page.html",
        {
            "title_text": "About / Terms / Privacy", "count": None,
            "columns": [], "rows": [], "form": form, "filters": None,
            "path": "/admin/about",
            "logo_preview": site.about_image_path or None,
        },
        admin=user,
    )


@router_about.post("/about/save")
async def about_save(request: Request, user: User = Depends(module_guard)):
    from app.services import panel_content_service as svc

    form = dict(await request.form())
    svc.save_pages(user, request, form)   # sanitize + save + audit
    return _redirect("/admin/about", "Pages saved (sanitized)")


# ---------------------------------------------------------------- site settings
@router_settings.get("/settings")
def settings_page(request: Request, user: User = Depends(module_guard)):
    from app.models.settings import get_site_settings
    from app.services.panel_render import render_panel

    site = get_site_settings()
    form = {
        "heading": "Company details (PDF headers)",
        "action": "/admin/settings/save",
        "submit": "Save settings",
        "fields": [
            {"name": "company_name", "label": "Company name",
             "value": site.company_name},
            {"name": "company_address", "label": "Address", "type": "textarea",
             "value": site.company_address},
            {"name": "company_phone", "label": "Phone", "type": "tel",
             "value": site.company_phone},
            {"name": "company_email", "label": "Email", "type": "email",
             "value": site.company_email},
            {"name": "logo", "label": "Application logo", "type": "file",
             "accept": "image/png,image/jpeg,image/webp",
             "hint": "Upload a PNG, JPEG or WebP image (up to 3 MB)."},
        ],
        "values": {},
    }
    return render_panel(
        request, "admin/generic/page.html",
        {
            "title_text": "Site settings", "count": None,
            "columns": [], "rows": [], "form": form, "filters": None,
            "path": "/admin/settings",
            "logo_preview": site.logo_path or None,
        },
        admin=user,
    )


@router_settings.post("/settings/save")
async def settings_save(request: Request, user: User = Depends(module_guard)):
    from app.services import panel_content_service as svc

    form = dict(await request.form())
    svc.save_site_settings(user, request, form)
    return _redirect("/admin/settings", "Settings saved")


# ---------------------------------------------------------------- audit viewer
@router_settings.get("/settings/audit")
def audit_page(request: Request, user: User = Depends(module_guard)):
    from app.services import panel_content_service as svc
    from app.services.panel_render import render_panel

    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", 25))
    except ValueError:
        page, page_size = 1, 25
    module = request.query_params.get("module") or None
    action = request.query_params.get("action") or None
    q = request.query_params.get("q") or None
    rows, total = svc.list_audit_logs(module, action, q, page, page_size)
    for r in rows:
        r["cells"] = [r["when"], r["admin"], r["action"], r["module"],
                      r["target"], r["summary"], r["ip"]]
        r["actions"] = []
    return render_panel(
        request, "admin/generic/page.html",
        {
            "title_text": f"Audit log ({total})", "count": total,
            "columns": ["When", "Admin", "Action", "Module", "Target",
                        "Summary", "IP"],
            "rows": rows, "form": None,
            "filters": {"action": "/admin/settings/audit", "fields": [
                {"name": "module", "label": "Module", "type": "text",
                 "value": module or "", "placeholder": "nurses"},
                {"name": "action", "label": "Action", "type": "text",
                 "value": action or "", "placeholder": "approve"},
                {"name": "q", "label": "Search", "type": "text",
                 "value": q or "", "placeholder": "summary / phone"},
            ]},
            "path": "/admin/settings/audit",
            "page": page, "page_size": page_size, "total": total,
        },
        admin=user,
    )
