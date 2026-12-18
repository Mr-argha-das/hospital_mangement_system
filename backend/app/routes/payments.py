"""Payment routes (prefix /payments).

- Amount KABHI client se nahi (create-order bodies mein amount field hi nahi).
- Webhook PUBLIC hai par raw-body X-Razorpay-Signature se protected;
  DB-work threadpool mein (async sirf body padhne ke liye).
"""
from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from app.core.dependencies import get_current_user
from app.models.user import User
from app.schemas.payments import CreateOrderPatient, VerifySignature
from app.services import payment_service

router = APIRouter(prefix="/payments", tags=["payments"])


@router.post("/create-order")
def create_order(user: User = Depends(get_current_user)) -> dict:
    """Joining-fee order — amount server-side (SiteSettings). Client ka amount
    field accept hi nahi hota."""
    return payment_service.create_joining_order(user)


@router.post("/create-order-patient")
def create_order_patient(
    payload: CreateOrderPatient, user: User = Depends(get_current_user)
) -> dict:
    """Patient fee order — amount = apne UNPAID bill ka total (server-side)."""
    return payment_service.create_patient_order(user, payload.bill_id)


@router.post("/verify-signature")
def verify_signature(
    payload: VerifySignature, user: User = Depends(get_current_user)
) -> dict:
    """HMAC verify -> PAID (idempotent). Galat signature -> 400."""
    return payment_service.verify_signature(
        payload.order_id, payload.payment_id, payload.signature
    )


@router.get("/status/{order_id}")
def order_status(order_id: str, user: User = Depends(get_current_user)) -> dict:
    """Sirf owner (ya admin)."""
    return payment_service.order_status(order_id, user)


@router.get("/my-status")
def my_status(user: User = Depends(get_current_user)) -> dict:
    """Joining fee paid? + client ko REQUIRE_ONBOARDING_PAYMENT flag."""
    return payment_service.my_status(user)


@router.post("/webhook")
async def webhook(request: Request) -> dict:
    """PUBLIC + signature-protected (raw body par HMAC). 400 if invalid.
    payment.captured -> PAID, payment.failed -> FAILED. Idempotent."""
    raw = await request.body()
    signature = request.headers.get("X-Razorpay-Signature")
    # async endpoint sirf body padhta hai; DB-work threadpool (rule 6)
    return await run_in_threadpool(payment_service.handle_webhook, raw, signature)
