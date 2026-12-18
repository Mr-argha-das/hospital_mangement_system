"""Medicine master ke liye Pydantic schemas."""
from typing import Optional

from pydantic import BaseModel, Field, model_validator


class MedicineCreate(BaseModel):
    name: str = Field(min_length=1)
    generic_name: Optional[str] = None
    form: Optional[str] = None
    strength: Optional[str] = None
    manufacturer: Optional[str] = None
    is_active: Optional[bool] = True


class MedicineUpdate(BaseModel):
    name: Optional[str] = None
    generic_name: Optional[str] = None
    form: Optional[str] = None
    strength: Optional[str] = None
    manufacturer: Optional[str] = None
    is_active: Optional[bool] = None

    @model_validator(mode="after")
    def _at_least_one(self):
        if all(
            getattr(self, f) is None
            for f in ("name", "generic_name", "form", "strength", "manufacturer", "is_active")
        ):
            raise ValueError("At least one field is required")
        return self
