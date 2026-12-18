"""Doctor ke liye Pydantic schemas."""
from typing import Optional

from pydantic import BaseModel, Field, model_validator

OID = r"^[0-9a-fA-F]{24}$"


class DoctorProfileUpdate(BaseModel):
    specialization: Optional[str] = None
    qualification: Optional[str] = None
    experience: Optional[str] = None

    @model_validator(mode="after")
    def _at_least_one(self):
        if self.specialization is None and self.qualification is None and self.experience is None:
            raise ValueError("At least one field is required")
        return self


class VisitStart(BaseModel):
    patient_id: str = Field(pattern=OID)


class VisitComplete(BaseModel):
    visit_id: str = Field(pattern=OID)


class PrescribeItem(BaseModel):
    """medicine_id (master se) ya medicine_name (free-text) — kam se kam ek."""

    medicine_id: Optional[str] = Field(default=None, pattern=OID)
    medicine_name: Optional[str] = None
    dosage: Optional[str] = None
    frequency: Optional[str] = None
    notes: Optional[str] = None

    @model_validator(mode="after")
    def _need_source(self):
        if not self.medicine_id and not self.medicine_name:
            raise ValueError("medicine_id or medicine_name is required")
        return self


class PrescribeRequest(BaseModel):
    patient_id: str = Field(pattern=OID)
    medications: list[PrescribeItem] = Field(min_length=1)
