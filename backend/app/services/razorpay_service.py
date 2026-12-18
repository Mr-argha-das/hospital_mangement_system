"""Razorpay client WRAP — sirf order creation SDK se; signature verification
stdlib `hmac` + `compare_digest` se (SDK ki zarurat nahi).

Tests isse mock karte hain (monkeypatch `create_order` / `verify_*`).
Keys missing = fail-loud 503 (payments bina keys ke chal hi nahi sakte).
Secrets kabhi log/response mein nahi.
"""
import hashlib
import hmac
import logging

from fastapi import HTTPException

from app.core.config import settings

logger = logging.getLogger("wecare.razorpay")


def _require_keys() -> None:
    if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
        raise HTTPException(
            status_code=503,
            detail="Razorpay configured nahi hai (RAZORPAY_KEY_ID/RAZORPAY_KEY_SECRET)",
        )


def create_order(amount_paise: int, receipt: str, notes: dict | None = None) -> dict:
    """Razorpay order create — amount INTEGER PAISE (rule 5)."""
    _require_keys()
    try:
        import razorpay
    except ImportError:  # pragma: no cover
        raise HTTPException(status_code=503, detail="razorpay package install nahi hai")
    client = razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))
    try:
        order = client.order.create(
            {
                "amount": int(amount_paise),
                "currency": "INR",
                "receipt": receipt,
                "notes": notes or {},
            }
        )
    except Exception as exc:
        # payload/keys kabhi log nahi
        logger.warning("razorpay order create failed: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Payment order banane mein fail")
    return order


def verify_payment_signature(order_id: str, payment_id: str, signature: str) -> bool:
    """HMAC-SHA256(order_id|payment_id, KEY_SECRET) vs signature — timing-safe."""
    secret = settings.RAZORPAY_KEY_SECRET
    if not secret or not signature:
        return False
    expected = hmac.new(
        secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


def verify_webhook_signature(raw_body: bytes, signature: str) -> bool:
    """HMAC-SHA256(raw body, WEBHOOK_SECRET ya KEY_SECRET) — timing-safe.
    Galat/missing signature = reject (fail closed)."""
    secret = settings.RAZORPAY_WEBHOOK_SECRET or settings.RAZORPAY_KEY_SECRET
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
