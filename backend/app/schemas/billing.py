"""Billing ke Pydantic schemas — SAAARA PAISA integer PAISE mein (rule 5)."""
from datetime import date
from typing import Optional

from pydantic import BaseModel, Field, field_validator

OID = r"^[0-9a-fA-F]{24}$"


class BillItemIn(BaseModel):
    description: str = Field(min_length=1)
    qty: float = Field(default=1, gt=0)
    rate: int = Field(default=0, ge=0)      # PAISE per unit
    # amount server compute karta hai (qty x rate) — client ka amount trust nahi


class BillGenerate(BaseModel):
    """Bill banao: ya to explicit items, ya duty-days se (attendance x price_perday)."""

    patient_id: str = Field(pattern=OID)
    period_from: date
    period_to: date
    items: Optional[list[BillItemIn]] = None
    from_duty: bool = False                 # True = assigned nurses ke attendance days
    discount: int = Field(default=0, ge=0)  # PAISE (flat)
    tax: int = Field(default=0, ge=0)       # PAISE (flat)

    @field_validator("period_to")
    @classmethod
    def _period_ok(cls, v: date, info) -> date:
        pf = info.data.get("period_from")
        if pf and v < pf:
            raise ValueError("period_to must be on/after period_from")
        return v


class BillUpdate(BaseModel):
    """Sirf DRAFT bill edit ho sakta hai (route par 409 guard)."""

    items: Optional[list[BillItemIn]] = None
    discount: Optional[int] = Field(default=None, ge=0)
    tax: Optional[int] = Field(default=None, ge=0)
    period_from: Optional[date] = None
    period_to: Optional[date] = None


class BillMarkPaid(BaseModel):
    """Manual cash/UPI entry — history mein MANUAL-* row banti hai."""

    mode: str = Field(min_length=1)         # e.g. CASH | UPI | BANK (free string)
    reference: Optional[str] = None
