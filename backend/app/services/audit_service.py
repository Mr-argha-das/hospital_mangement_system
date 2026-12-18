"""Audit helper — har mutating admin action ke liye ek call.

Usage: log_audit(request, admin, action="approve", module="nurses",
                  target_id=str(id), summary="Nurse approved")
"""
import logging

from fastapi import Request

from app.models.audit import AdminAuditLog
from app.models.user import User

logger = logging.getLogger("wecare.audit")


def client_ip(request: Request | None) -> str:
    if request is None or request.client is None:
        return ""
    return request.client.host or ""


def log_audit(
    request: Request | None,
    admin: User,
    action: str,
    module: str,
    target_id: str | None = None,
    summary: str = "",
) -> AdminAuditLog:
    """Audit row banao. Fail ho to request rukti NAHI (sirf error log)."""
    try:
        return AdminAuditLog(
            admin=admin,
            action=action,
            module=module,
            target_id=str(target_id) if target_id else None,
            ip=client_ip(request),
            summary=summary[:500],
        ).save()
    except Exception:  # pragma: no cover - audit fail kabhi request na roke
        logger.warning("Audit log failed", exc_info=True)
        raise
