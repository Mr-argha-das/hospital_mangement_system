"""Panel Data Import: 5-step wizard (upload, detect+preview, confirm, run,
report), history, rollback, template download.

Security (spec): module `imports` (super-admin default), CSRF (router-level),
audit rows sirf file-hash + counts (PII kabhi nahi), report sirf creator ya
super-admin, only-one-import lock.
"""
import hashlib
import re
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

from app.core.config import settings
from app.models.import_batch import ImportBatch
from app.models.user import User
from app.routes.panel._common import module_guard
from app.services.audit_service import log_audit
from app.services.import_service import importer
from app.services.import_service.parser import (
    MAX_UPLOAD_BYTES,
    ImportFileError,
    parse_workbook,
    validate_upload,
)
from app.services.import_service.sheets import (
    GROUP_BILLING,
    STATUS_MATCHED,
    detect_sheets,
)

router = APIRouter()

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def _redirect(location: str, message: str, category: str = "success") -> RedirectResponse:
    from app.services.panel_auth import set_flash

    resp = RedirectResponse(location, status_code=302)
    set_flash(resp, message, category)
    return resp


def _flags() -> tuple[bool, bool]:
    return bool(settings.ADMIN_SHOW_BILLING), bool(settings.ADMIN_SHOW_PAYMENTS)


def _get_batch(batch_id: str) -> ImportBatch:
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        oid = ObjectId(batch_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=404, detail="Import batch not found")
    batch = ImportBatch.objects(id=oid).first()
    if batch is None:
        raise HTTPException(status_code=404, detail="Import batch not found")
    return batch


def _can_access(user: User, batch: ImportBatch) -> bool:
    """Report/raw file: sirf creator ya super-admin (spec)."""
    from app.core.permissions import is_super_admin

    if is_super_admin(user):
        return True
    return batch.created_by is not None and batch.created_by.id == user.id


# ---------------------------------------------------------------- 1 upload
@router.get("/import")
def import_home(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    batches = list(ImportBatch.objects.order_by("-created_at").limit(100))
    running = ImportBatch.running()
    billing, payments = _flags()
    ctx = {
        "batches": [
            {
                "id": str(b.id),
                "file_name": b.file_name or "—",
                "status": b.status,
                "created_by": b.created_by_name or "—",
                "created_at": b.created_at.strftime("%Y-%m-%d %H:%M")
                if b.created_at else "—",
                "created": b.created_count,
                "merged": b.merged_count,
                "skipped": b.skipped_count,
                "errors": b.error_count,
                "warnings": b.warning_count,
            }
            for b in batches
        ],
        "running": running is not None,
        "billing_enabled": billing and payments,
        "max_mb": MAX_UPLOAD_BYTES // (1024 * 1024),
    }
    return render_panel(request, "admin/import/index.html", ctx, admin=user)


@router.post("/import/upload")
async def import_upload(request: Request, user: User = Depends(module_guard)):
    if ImportBatch.running() is not None:
        return _redirect("/admin/import",
                         "An import is already running", "warning")

    form = await request.form()
    upload = form.get("file")
    if upload is None or not hasattr(upload, "read"):
        return _redirect("/admin/import", "File select karein", "warning")

    data = await upload.read()
    filename = Path(getattr(upload, "filename", "") or "").name
    try:
        validate_upload(filename, data)
    except ImportFileError as e:
        return _redirect("/admin/import", str(e), "danger")

    safe_name = _SAFE_NAME.sub("_", filename)[:100] or "import.xlsx"
    # random naam (private storage — guessable nahi)
    file_path = importer.uploads_dir() / (
        hashlib.sha256(data).hexdigest()[:16] + ".xlsx"
    )
    file_path.write_bytes(data)

    batch = ImportBatch(
        status=ImportBatch.STATUS_QUEUED,
        file_name=safe_name,
        file_hash=hashlib.sha256(data).hexdigest(),
        file_path=str(file_path),
        created_by=user,
        created_by_name=user.name or user.phone[-4:],
    ).save()

    log_audit(
        request, user, action="import_upload", module="imports",
        target_id=str(batch.id),
        summary=f"file={safe_name} hash={batch.file_hash[:12]} size={len(data)}",
    )
    return _redirect(f"/admin/import/preview?id={batch.id}",
                     "File uploaded - preview ready")


# ---------------------------------------------------------------- 2+3+4
@router.get("/import/preview")
def import_preview(request: Request, user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel
    from app.services.import_service.dry_run import build_plan

    qp = request.query_params
    batch = _get_batch(qp.get("id") or "")
    if batch.status != ImportBatch.STATUS_QUEUED:
        return _redirect(f"/admin/import/{batch.id}", "Batch already processed")
    if not Path(batch.file_path).exists():
        return _redirect("/admin/import", "Upload file missing - dobara upload karein", "danger")

    try:
        parsed = parse_workbook(batch.file_path)
    except ImportFileError as e:
        return _redirect("/admin/import", str(e), "danger")

    billing, payments = _flags()
    include_closed = qp.get("closed") != "0"
    detections = detect_sheets(parsed)
    selected = set(qp.getlist("sel")) if "sel" in qp else None
    plan = build_plan(
        parsed,
        include_closed=include_closed,
        billing_enabled=billing,
        payments_enabled=payments,
        selected=selected,
    )

    # selected sheet ka paginated row table
    sheet_key = qp.get("sheet") or ""
    try:
        page = max(1, int(qp.get("page") or "1"))
    except ValueError:
        page = 1
    page_size = 25
    active = None
    for sp in plan.sheet_plans:
        if sp.name == sheet_key or sp.name.strip().lower() == sheet_key:
            active = sp
            break
    if active is None:
        active = next(
            (sp for sp in plan.sheet_plans if sp.status == STATUS_MATCHED
             and sp.rows),
            plan.sheet_plans[0] if plan.sheet_plans else None,
        )
    rows_page = []
    total_rows = 0
    row_filter = qp.get("filter") or ""
    if active is not None:
        filtered = active.rows
        if row_filter == "error":
            filtered = [r for r in filtered if r.action == "error"]
        elif row_filter == "warning":
            filtered = [r for r in filtered if r.warnings]
        elif row_filter == "create":
            filtered = [r for r in filtered
                        if r.action in ("create", "merge")]
        total_rows = len(filtered)
        start = (page - 1) * page_size
        rows_page = filtered[start:start + page_size]

    ctx = {
        "batch": {
            "id": str(batch.id),
            "file_name": batch.file_name,
            "hash12": (batch.file_hash or "")[:12],
        },
        "detections": [
            {
                "name": d.name,
                "status": d.status,
                "entity": d.entity,
                "group": d.group,
                "rows": d.row_count,
                "missing": d.missing_columns,
                "unexpected": d.unexpected_columns,
                "note": d.skip_reason,
                "default_selected": d.default_selected,
                "selectable": d.status == STATUS_MATCHED
                and d.group != GROUP_BILLING or (d.group == GROUP_BILLING
                                                 and billing and payments),
            }
            for d in detections
        ],
        "sheet_plans": [
            {
                "name": sp.name,
                "key": sp.name.strip().lower(),
                "counts": sp.counts,
                "note": sp.note,
                "has_rows": bool(sp.rows),
            }
            for sp in plan.sheet_plans
        ],
        "totals": plan.totals,
        "notes": plan.notes,
        "include_closed": include_closed,
        "billing_enabled": billing and payments,
        "closed_count": sum(
            1 for sp in plan.sheet_plans
            if sp.name.strip().lower() == "patient_profile"
            for r in sp.rows if r.action == "skip"
            and "Closed patient" in (r.reason or "")
        ),
        "active_sheet": {
            "name": active.name if active else "",
            "key": active.name.strip().lower() if active else "",
            "page": page,
            "page_count": max(1, (total_rows + page_size - 1) // page_size),
            "total": total_rows,
            "counts": active.counts if active else {},
            "note": active.note if active else "",
            "filter": row_filter,
        } if active else None,
        "rows": [
            {
                "row": r.row_number,
                "action": r.action,
                "reason": r.reason,
                "error": r.error,
                "warnings": r.warnings,
                "display": list(r.display.items())[:5],
            }
            for r in rows_page
        ],
        "step": 3,
    }
    return render_panel(request, "admin/import/preview.html", ctx, admin=user)


@router.post("/import/{batch_id}/start")
async def import_start(
    batch_id: str, request: Request, background_tasks: BackgroundTasks,
    user: User = Depends(module_guard),
):
    batch = _get_batch(batch_id)
    if batch.status != ImportBatch.STATUS_QUEUED:
        return _redirect(f"/admin/import/{batch.id}",
                         "Batch already processed", "warning")
    if ImportBatch.running() is not None:
        return _redirect("/admin/import",
                         "An import is already running", "warning")

    form = await request.form()
    if str(form.get("backup_tick") or "") != "on":
        return _redirect(f"/admin/import/preview?id={batch.id}",
                         "Backup tick karein (I have taken a backup)",
                         "warning")
    if str(form.get("confirm_text") or "").strip() != "IMPORT":
        return _redirect(f"/admin/import/preview?id={batch.id}",
                         "Confirmation mein IMPORT type karein", "warning")

    sheets: list[str] = []
    for s in form.getlist("sheets"):
        # browser checkbox repeated keys bhi aate hain, comma-list bhi
        sheets.extend(x.strip() for x in str(s).split(",") if x.strip())
    if not sheets:
        return _redirect(f"/admin/import/preview?id={batch.id}",
                         "Kam se kam ek sheet select karein", "warning")

    billing, payments = _flags()
    if not (billing and payments):
        # billing sheets flag-off par kabhi select nahi ho sakti
        sheets = [s for s in sheets
                  if s.strip().lower() not in
                  ("patient_bill", "patient_invoice",
                   "all_payments_history", "user_joining_fees")]

    batch.selected_sheets = sheets
    inc_vals = form.getlist("include_closed")
    batch.include_closed = (inc_vals[-1] == "on") if inc_vals else True
    batch.billing_enabled = billing
    batch.payments_enabled = payments
    batch.status = ImportBatch.STATUS_RUNNING
    batch.started_at = importer._now()
    batch.save()

    log_audit(
        request, user, action="import_start", module="imports",
        target_id=str(batch.id),
        summary=f"hash={batch.file_hash[:12]} sheets={len(sheets)} "
                f"closed={'on' if batch.include_closed else 'off'}",
    )
    background_tasks.add_task(importer.run_batch, str(batch.id))
    return RedirectResponse(f"/admin/import/{batch.id}", status_code=302)


# ---------------------------------------------------------------- 5 report
@router.get("/import/{batch_id}/progress")
def import_progress(batch_id: str, user: User = Depends(module_guard)):
    batch = _get_batch(batch_id)
    if not _can_access(user, batch):
        raise HTTPException(status_code=403, detail="Not allowed")
    return {
        "status": batch.status,
        "created": batch.created_count,
        "merged": batch.merged_count,
        "skipped": batch.skipped_count,
        "errors": batch.error_count,
        "warnings": batch.warning_count,
        "counters": batch.counters,
    }


@router.get("/import/{batch_id}")
def import_report(batch_id: str, request: Request,
                  user: User = Depends(module_guard)):
    from app.services.panel_render import render_panel

    batch = _get_batch(batch_id)
    if batch.status == ImportBatch.STATUS_QUEUED:
        return _redirect(f"/admin/import/preview?id={batch.id}",
                         "Preview par ja kar confirm karein")
    if not _can_access(user, batch):
        raise HTTPException(status_code=403, detail="Not allowed")

    report_exists = bool(batch.report_path) and Path(batch.report_path).exists()
    # error details (pehli 50) — user ko CSV download ki zaroorat nahi
    error_rows: list[dict] = []
    if report_exists:
        import csv as _csv
        try:
            with open(batch.report_path, newline="", encoding="utf-8") as fh:
                for rec in _csv.DictReader(fh):
                    if rec.get("action") == "error":
                        error_rows.append({
                            "sheet": rec.get("sheet", ""),
                            "row": rec.get("row", ""),
                            "msg": (rec.get("error") or rec.get("reason")
                                    or "")[:200],
                        })
                    if len(error_rows) >= 50:
                        break
        except OSError:
            pass
    ctx = {
        "error_rows": error_rows,
        "batch": {
            "id": str(batch.id),
            "file_name": batch.file_name or "—",
            "hash12": (batch.file_hash or "")[:12],
            "status": batch.status,
            "created_by": batch.created_by_name or "—",
            "started_at": batch.started_at.strftime("%Y-%m-%d %H:%M:%S")
            if batch.started_at else "—",
            "finished_at": batch.finished_at.strftime("%Y-%m-%d %H:%M:%S")
            if batch.finished_at else "—",
            "created": batch.created_count,
            "merged": batch.merged_count,
            "skipped": batch.skipped_count,
            "errors": batch.error_count,
            "warnings": batch.warning_count,
            "error_message": batch.error_message or "",
            "failed_position": batch.failed_position or "",
            "include_closed": batch.include_closed,
        },
        "counters": [
            {"sheet": k, **v} for k, v in (batch.counters or {}).items()
        ],
        "report_exists": report_exists,
        "can_rollback": batch.status in (
            ImportBatch.STATUS_DONE, ImportBatch.STATUS_FAILED,
        ),
        "step": 5,
    }
    return render_panel(request, "admin/import/report.html", ctx, admin=user)


@router.get("/import/{batch_id}/report.csv")
def import_report_csv(batch_id: str, request: Request,
                      user: User = Depends(module_guard)):
    batch = _get_batch(batch_id)
    if not _can_access(user, batch):
        raise HTTPException(status_code=403, detail="Not allowed")
    if not batch.report_path or not Path(batch.report_path).exists():
        raise HTTPException(status_code=404, detail="Report not found")
    log_audit(
        request, user, action="import_report_download", module="imports",
        target_id=str(batch.id),
        summary=f"hash={batch.file_hash[:12]}",
    )
    return FileResponse(
        batch.report_path,
        media_type="text/csv",
        headers={
            "Content-Disposition":
                f'attachment; filename="import-report-{batch.id}.csv"'
        },
    )


@router.post("/import/{batch_id}/rollback")
def import_rollback(batch_id: str, request: Request,
                    user: User = Depends(module_guard)):
    batch = _get_batch(batch_id)
    if not _can_access(user, batch):
        raise HTTPException(status_code=403, detail="Not allowed")
    try:
        deleted = importer.rollback_batch(batch)
    except importer.RollbackRefused as e:
        return _redirect(f"/admin/import/{batch.id}", str(e), "danger")
    log_audit(
        request, user, action="import_rollback", module="imports",
        target_id=str(batch.id),
        summary=f"hash={batch.file_hash[:12]} deleted={deleted}",
    )
    return _redirect(f"/admin/import/{batch.id}",
                     f"Rolled back - {deleted} document(s) deleted")


# ---------------------------------------------------------------- templates
@router.get("/import/template/{kind}.xlsx")
def import_template(kind: str, request: Request,
                    user: User = Depends(module_guard)):
    from app.services.import_service.xlsx_templates import build_template

    if kind not in ("nurses", "patients", "doctors", "leads"):
        raise HTTPException(status_code=404, detail="Unknown template")
    data = build_template(kind)
    log_audit(
        request, user, action="import_template", module="imports",
        target_id=kind, summary=f"Template download: {kind}",
    )
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument"
                   ".spreadsheetml.sheet",
        headers={"Content-Disposition":
                 f'attachment; filename="{kind}-template.xlsx"'},
    )
