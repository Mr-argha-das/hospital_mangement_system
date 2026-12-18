"""Payment orchestration — order rows, verify, webhook.
Razorpay CLIENT sirf `razorpay_service` mein; yahan sirf DB-workflow.

SAFETY RULES:
- Amount KABHI client se nahi (SiteSettings ya bill se).
- Sirf verified signature / verified webhook hi PAID likhta hai.
- Idempotent: unique razorpay_payment_id + duplicate-verify no-op.
- Secrets/payloads kabhi log nahi.
"""
import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from mongoengine.errors import NotUniqueError

from app.core.config import settings
from app.models.money import (
    AllPaymentsHistory,
    PatientBill,
    UserJoiningFees,
)
from app.models.patient import PatientProfile
from app.models.settings import get_site_settings
from app.models.user import User
from app.services import razorpay_service

logger = logging.getLogger("wecare.payments")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _order_response(order_id: str, amount_paise: int) -> dict:
    return {
        "order_id": order_id,
        "amount": int(amount_paise),  # PAISE
        "currency": "INR",
        "key_id": settings.RAZORPAY_KEY_ID,  # public hai (checkout ke liye)
    }


# ---------------------------------------------------------------- create orders
def create_joining_order(user: User) -> dict:
    """Joining-fee order — amount SERVER-SIDE (SiteSettings), client ka koi
    amount field hi accept nahi hota."""
    site = get_site_settings()
    amount = int(site.joining_fee_amount or 0)
    if amount <= 0:
        raise HTTPException(
            status_code=400, detail="Joining fee configured nahi hai (admin SiteSettings)"
        )
    if UserJoiningFees.objects(user=user, status="PAID").first() is not None:
        raise HTTPException(status_code=409, detail="Joining fee already paid")

    order = razorpay_service.create_order(
        amount,
        receipt=f"join-{user.id}",
        notes={"user_id": str(user.id), "purpose": "JOINING"},
    )
    order_id = order["id"]
    UserJoiningFees(
        user=user, amount=amount, status="CREATED", order_id=order_id
    ).save()
    AllPaymentsHistory(
        user=user,
        purpose="JOINING",
        amount=amount,
        razorpay_order_id=order_id,
        # placeholder unique-index ko safe rakhta hai (null-null trap nahi)
        razorpay_payment_id=f"PENDING-{order_id}",
        status="CREATED",
    ).save()
    return _order_response(order_id, amount)


def create_patient_order(user: User, bill_id: str) -> dict:
    """Patient apna UNPAID bill — amount = bill.total (server-side)."""
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        bill = PatientBill.objects(id=ObjectId(bill_id)).first()
    except (InvalidId, TypeError):
        bill = None
    if bill is None:
        raise HTTPException(status_code=404, detail="Bill not found")

    patient = PatientProfile.objects(user=user).first()
    if patient is None or bill.patient.id != patient.id:
        raise HTTPException(status_code=404, detail="Bill not found")  # own bill hi
    if bill.status != "UNPAID":
        raise HTTPException(status_code=409, detail="Bill is not UNPAID")
    amount = int(bill.total)
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Bill amount zero hai")

    order = razorpay_service.create_order(
        amount,
        receipt=f"bill-{bill.bill_no}",
        notes={"bill_id": str(bill.id), "purpose": "BILL"},
    )
    order_id = order["id"]
    AllPaymentsHistory(
        user=user,
        purpose="BILL",
        amount=amount,
        razorpay_order_id=order_id,
        razorpay_payment_id=f"PENDING-{order_id}",
        status="CREATED",
        bill=bill,
    ).save()
    return _order_response(order_id, amount)


# ---------------------------------------------------------------- mark PAID (idempotent)
def _mark_paid_by_order(order_id: str, payment_id: str, raw: str | None = None) -> dict:
    """Verified payment -> PAID. DOBARA call = no-op (double-credit NAHI)."""
    from mongoengine import Q

    hist = (
        AllPaymentsHistory.objects(
            Q(razorpay_payment_id=payment_id) | Q(razorpay_order_id=order_id)
        )
        .first()
    )
    if hist is not None and hist.status == "PAID":
        return {"status": "PAID", "idempotent": True}

    if hist is None:
        # create-order row nahi mili (seedha webhook aaya) — link dhoondho
        join = UserJoiningFees.objects(order_id=order_id).first()
        purpose = "JOINING" if join is not None else "OTHER"
        hist = AllPaymentsHistory(
            user=join.user if join else _system_user(),
            purpose=purpose,
            amount=int(join.amount) if join else 0,
            razorpay_order_id=order_id,
            razorpay_payment_id=payment_id,
            status="CREATED",
        )

    hist.status = "PAID"
    hist.razorpay_payment_id = payment_id
    hist.updated_at = utcnow()
    if raw is not None:
        hist.raw_webhook = raw[:2000]
    try:
        hist.save()
    except NotUniqueError:
        # isi payment_id ki row pehle se hai = duplicate event -> no double-record
        return {"status": "PAID", "idempotent": True}

    # linked records bhi settle
    join = UserJoiningFees.objects(order_id=order_id).first()
    if join is not None:
        join.status = "PAID"
        join.payment_id = payment_id
        join.save()
    if hist.bill is not None:
        bill = hist.bill
        if bill.status != "PAID":
            bill.status = "PAID"
            bill.paid_at = utcnow()
            bill.save()
    return {"status": "PAID", "idempotent": False}


def _system_user() -> User:
    """Webhook ke liye fallback user (admin)."""
    admin = User.objects(role="ADMIN").first()
    if admin is None:  # pragma: no cover
        raise HTTPException(status_code=500, detail="No admin user for webhook")
    return admin


def _mark_failed(order_id: str, payment_id: str, raw: str | None = None) -> dict:
    from mongoengine import Q

    hist = AllPaymentsHistory.objects(
        Q(razorpay_payment_id=payment_id) | Q(razorpay_order_id=order_id)
    ).first()
    if hist is None:
        join = UserJoiningFees.objects(order_id=order_id).first()
        hist = AllPaymentsHistory(
            user=join.user if join else _system_user(),
            purpose="JOINING" if join else "OTHER",
            amount=int(join.amount) if join else 0,
            razorpay_order_id=order_id,
            razorpay_payment_id=payment_id,
            status="FAILED",
        )
    elif hist.status == "PAID":
        # PAID ko FAILED kabhi mat girao (captured ke baad failed event aaya ho)
        return {"status": "PAID", "idempotent": True}
    hist.status = "FAILED"
    hist.razorpay_payment_id = payment_id
    hist.updated_at = utcnow()
    if raw is not None:
        hist.raw_webhook = raw[:2000]
    try:
        hist.save()
    except NotUniqueError:
        return {"status": "FAILED", "idempotent": True}
    return {"status": "FAILED", "idempotent": False}


# ---------------------------------------------------------------- verify / webhook
def verify_signature(order_id: str, payment_id: str, signature: str) -> dict:
    """Checkout se aaya signature HMAC se verify — sirf yahi PAID likhta hai."""
    if not razorpay_service.verify_payment_signature(order_id, payment_id, signature):
        raise HTTPException(status_code=400, detail="Invalid payment signature")
    return _mark_paid_by_order(order_id, payment_id)


def handle_webhook(raw_body: bytes, signature: str | None) -> dict:
    """Public endpoint par protection: raw-body HMAC signature.
    Events: payment.captured -> PAID, payment.failed -> FAILED. Idempotent."""
    if not razorpay_service.verify_webhook_signature(raw_body, signature or ""):
        raise HTTPException(status_code=400, detail="Invalid webhook signature")

    import json

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid webhook payload")

    event = payload.get("event", "")
    entity = (
        payload.get("payload", {}).get("payment", {}).get("entity", {}) or {}
    )
    payment_id = entity.get("id")
    order_id = entity.get("order_id")
    raw = raw_body.decode("utf-8", errors="replace")[:2000]

    if event in ("payment.captured", "payment.authorized") and payment_id and order_id:
        return _mark_paid_by_order(order_id, payment_id, raw=raw)
    if event == "payment.failed" and payment_id and order_id:
        return _mark_failed(order_id, payment_id, raw=raw)
    return {"status": "ignored", "event": event}


# ---------------------------------------------------------------- read endpoints
def order_status(order_id: str, requester: User) -> dict:
    hist = AllPaymentsHistory.objects(razorpay_order_id=order_id).first()
    if hist is None:
        raise HTTPException(status_code=404, detail="Order not found")
    is_admin = requester.role == "ADMIN"
    if hist.user.id != requester.id and not is_admin:
        raise HTTPException(status_code=403, detail="Not your order")
    return {
        "order_id": hist.razorpay_order_id,
        "status": hist.status,
        "amount": hist.amount,
        "currency": hist.currency,
        "purpose": hist.purpose,
        "updated_at": hist.updated_at,
    }


def my_status(user: User) -> dict:
    """Joining fee paid ya nahi + client ko batata hai ki fee zaruri hai ya nahi."""
    site = get_site_settings()
    paid_row = UserJoiningFees.objects(user=user, status="PAID").first()
    latest = (
        UserJoiningFees.objects(user=user).order_by("-created_at").first()
    )
    return {
        "require_onboarding_payment": settings.REQUIRE_ONBOARDING_PAYMENT,
        "joining_fee_amount": int(site.joining_fee_amount or 0),  # PAISE
        "paid": paid_row is not None,
        "order_id": latest.order_id if latest else None,
        "latest_status": latest.status if latest else None,
    }
