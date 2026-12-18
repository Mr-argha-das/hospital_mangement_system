"""Payments ke Pydantic schemas. NOTE: amount KABHI client se nahi aata
(server-side decide hota hai) — isliye create-order bodies mein amount field hi nahi."""
from typing import Optional

from pydantic import BaseModel, Field

OID = r"^[0-9a-fA-F]{24}$"


class CreateOrderPatient(BaseModel):
    """Patient apna UNPAID bill pay karega — amount = bill.total (server-side)."""

    bill_id: str = Field(pattern=OID)


class VerifySignature(BaseModel):
    """Razorpay checkout se aata hai — signature HMAC se verify hota hai."""

    order_id: str = Field(min_length=1)
    payment_id: str = Field(min_length=1)
    signature: str = Field(min_length=1)
