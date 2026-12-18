"""Staff ke liye Pydantic schemas."""
from typing import Optional

from pydantic import BaseModel, Field, model_validator


class StaffApply(BaseModel):
    designation: str = Field(min_length=1)
    department: str = Field(min_length=1)


class StaffProfileUpdate(BaseModel):
    designation: Optional[str] = None
    department: Optional[str] = None

    @model_validator(mode="after")
    def _at_least_one(self):
        if self.designation is None and self.department is None:
            raise ValueError("At least one of designation / department is required")
        return self
