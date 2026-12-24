"""Patient domain ke shared Pydantic schemas (nurse POST bodies bhi yahin se)."""
from typing import Optional

from pydantic import BaseModel, Field, model_validator

OID = r"^[0-9a-fA-F]{24}$"


class PatientProfileUpdate(BaseModel):
    name: Optional[str] = None
    age: Optional[float] = Field(default=None, ge=0, le=150)
    gender: Optional[str] = None
    address: Optional[str] = None
    diagnosis: Optional[str] = None
    father_husband: Optional[str] = Field(default=None, max_length=200)
    relative_number: Optional[str] = Field(default=None, max_length=15)
    alternative_number: Optional[str] = Field(default=None, max_length=15)


class DocumentCreate(BaseModel):
    title: str = Field(min_length=1)
    file_url: str = Field(min_length=1)


class DocumentUpdate(BaseModel):
    title: Optional[str] = None
    file_url: Optional[str] = None

    @model_validator(mode="after")
    def _at_least_one(self):
        if self.title is None and self.file_url is None:
            raise ValueError("At least one of title / file_url is required")
        return self


class VitalsCreate(BaseModel):
    """Vitals entry — numeric fields float, baaki text. Kam se kam ek
    core measurement required (warna 422)."""

    bp: Optional[str] = None
    pulse: Optional[float] = None
    temperature: Optional[float] = None
    spo2: Optional[float] = None
    rbs: Optional[float] = None
    bipap_ventilator: Optional[str] = None
    iv_fluids: Optional[str] = None
    suction: Optional[str] = None
    feeding_tube: Optional[str] = None
    vomit_aspirate: Optional[str] = None
    urine: Optional[str] = None
    stool: Optional[str] = None
    other: Optional[str] = None

    @model_validator(mode="after")
    def _at_least_one_measurement(self):
        core = (self.bp, self.pulse, self.temperature, self.spo2, self.rbs)
        if all(v is None for v in core):
            raise ValueError("At least one of bp / pulse / temperature / spo2 / rbs is required")
        return self


class NoteCreate(BaseModel):
    content: str = Field(min_length=1)


class MedicationCreate(BaseModel):
    medicine_name: str = Field(min_length=1)
    dosage: Optional[str] = None
    frequency: Optional[str] = None
    notes: Optional[str] = None
