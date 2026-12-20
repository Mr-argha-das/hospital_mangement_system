"""Billing service: atomic bill_no, totals, generate (items ya duty-days).

- bill_no = WC-YYYYMM-0001 — BillCounter atomic $inc se (count()+1 race nahi).
- Money INTEGER PAISE (rule 5); discount/tax FLAT paise (OQ#1).
- Duty-days bill = assigned nurses ke ATTENDANCE dates (period mein) x price_perday.
"""
import uuid
from datetime import date, datetime, timezone

from fastapi import HTTPException
from mongoengine.errors import NotUniqueError

from app.models.money import (
    AllPaymentsHistory,
    BillCounter,
    BillItem,
    PatientBill,
)
from app.models.nurse import NurseAttendance, NurseDuty
from app.models.patient import PatientProfile
from app.models.user import User
from app.schemas.billing import BillGenerate, BillItemIn, BillMarkPaid, BillUpdate


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------- bill number
def next_bill_no() -> str:
    """Atomic counter — repeated calls bhi unique numbers deti hain."""
    month = utcnow().strftime("%Y%m")
    counter = BillCounter.objects(month=month).modify(
        upsert=True,
        new=True,
        set_on_insert__month=month,
        inc__seq=1,
    )
    if counter is None:  # pragma: no cover — defensive
        raise HTTPException(status_code=500, detail="Bill counter failed")
    return f"WC-{month}-{int(counter.seq):04d}"


# ---------------------------------------------------------------- items/totals
def build_items(items_in: list[BillItemIn]) -> list[BillItem]:
    """Client ka amount TRUST nahi — server qty x rate compute karta hai."""
    out = []
    for it in items_in:
        amount = int(round(float(it.qty) * int(it.rate)))
        out.append(
            BillItem(description=it.description, qty=float(it.qty), rate=int(it.rate), amount=amount)
        )
    return out


def items_from_duty(patient: PatientProfile, period_from: date, period_to: date) -> list[BillItem]:
    """Assigned nurses ke attendance days (period mein) x unki duty price_perday."""
    items: list[BillItem] = []
    duties = NurseDuty.objects(patient=patient)
    for duty in duties:
        rows = NurseAttendance.objects(
            nurse=duty.nurse,
            date__gte=period_from,
            date__lte=period_to,
            punch_in_at__ne=None,
        )
        days = len({r.date for r in rows})
        rate = int(duty.price_perday or 0)
        if days and rate:
            nurse_name = getattr(duty.nurse, "name", None) or "Nurse"
            items.append(
                BillItem(
                    description=f"Nursing care - {nurse_name}",
                    qty=days,
                    rate=rate,
                    amount=days * rate,
                )
            )
    if not items:
        raise HTTPException(
            status_code=400,
            detail="No duty attendance or price_perday found for this period",
        )
    return items


def compute_totals(items: list[BillItem], discount: int, tax: int) -> tuple[int, int, int]:
    """subtotal, total = subtotal - discount + tax (clamp >= 0)."""
    subtotal = sum(int(i.amount) for i in items)
    total = subtotal - int(discount) + int(tax)
    return subtotal, max(total, 0)


# ---------------------------------------------------------------- CRUD
def generate_bill(payload: BillGenerate, admin: User) -> PatientBill:
    patient = PatientProfile.objects(id=payload.patient_id).first()
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")

    if payload.from_duty:
        items = items_from_duty(patient, payload.period_from, payload.period_to)
    elif payload.items:
        items = build_items(payload.items)
    else:
        raise HTTPException(
            status_code=422, detail="items or from_duty — at least one is required"
        )

    subtotal, total = compute_totals(items, payload.discount, payload.tax)
    bill = PatientBill(
        patient=patient,
        bill_no=next_bill_no(),
        period_from=payload.period_from,
        period_to=payload.period_to,
        items=items,
        subtotal=subtotal,
        discount=int(payload.discount),
        tax=int(payload.tax),
        total=total,
        status="DRAFT",
        created_by=admin,
    ).save()
    return bill


def update_bill(bill: PatientBill, payload: BillUpdate) -> PatientBill:
    if bill.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Only DRAFT bills can be edited")
    fields = payload.model_dump(exclude_unset=True)
    if "items" in fields and fields["items"] is not None:
        bill.items = build_items([BillItemIn(**i) for i in fields.pop("items")])
    for key, value in fields.items():
        setattr(bill, key, value)
    bill.subtotal, bill.total = compute_totals(bill.items, int(bill.discount or 0), int(bill.tax or 0))
    bill.updated_at = utcnow()
    bill.save()
    return bill


def finalize_bill(bill: PatientBill) -> PatientBill:
    if bill.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Only DRAFT bill can be finalized")
    bill.status = "UNPAID"
    bill.updated_at = utcnow()
    bill.save()
    return bill


def mark_bill_paid(bill: PatientBill, payload: BillMarkPaid, admin: User) -> PatientBill:
    """Manual cash/UPI entry — history mein MANUAL-* row (unique payment id)."""
    if bill.status != "UNPAID":
        raise HTTPException(status_code=409, detail="Only UNPAID bill can be marked paid")
    bill.status = "PAID"
    bill.paid_at = utcnow()
    bill.updated_at = utcnow()
    bill.save()

    user = admin  # admin hi manual entry karta hai
    AllPaymentsHistory(
        user=user,
        purpose="BILL",
        amount=int(bill.total),
        currency="INR",
        razorpay_order_id=f"MANUAL-{bill.bill_no}",
        razorpay_payment_id=f"MANUAL-{uuid.uuid4().hex}",
        status="PAID",
        raw_webhook=f"manual:{payload.mode}:{payload.reference or ''}"[:2000],
        bill=bill,
    ).save()
    return bill


def bill_out(b: PatientBill, include_items: bool = True) -> dict:
    out = {
        "id": str(b.id),
        "bill_no": b.bill_no,
        "patient_id": str(b.patient.id),
        "period_from": b.period_from,
        "period_to": b.period_to,
        "subtotal": b.subtotal,
        "discount": b.discount,
        "tax": b.tax,
        "total": b.total,
        "status": b.status,
        "paid_at": b.paid_at,
        "created_at": b.created_at,
    }
    if include_items:
        out["items"] = [
            {
                "description": i.description,
                "qty": i.qty,
                "rate": i.rate,
                "amount": i.amount,
            }
            for i in b.items
        ]
    return out
