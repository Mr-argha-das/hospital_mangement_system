"""Salary ke Pydantic schemas — saara paisa integer PAISE (rule 5)."""
from typing import Optional

from pydantic import BaseModel, Field

OID = r"^[0-9a-fA-F]{24}$"
MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"


class AdvanceRequestIn(BaseModel):
    amount: int = Field(gt=0)  # PAISE (> 0 hi allowed)


class SalaryGenerateIn(BaseModel):
    month: str = Field(pattern=MONTH)  # "YYYY-MM"


class SalaryMarkPaidIn(BaseModel):
    mode: str = Field(min_length=1)            # cash/upi/bank transfer
    reference: Optional[str] = None
