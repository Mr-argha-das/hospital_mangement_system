"""Relative ke liye Pydantic schemas."""
from pydantic import BaseModel, Field, field_validator

from app.models.patient import RELATIVE_PERMISSIONS

OID = r"^[0-9a-fA-F]{24}$"


class RelativeRequestAccess(BaseModel):
    patient_id: str = Field(pattern=OID)
    permissions: list[str] = Field(min_length=1)

    @field_validator("permissions")
    @classmethod
    def _validate_permissions(cls, v: list[str]) -> list[str]:
        unknown = [p for p in v if p not in RELATIVE_PERMISSIONS]
        if unknown:
            raise ValueError(
                f"Unknown permissions: {', '.join(unknown)}. "
                f"Allowed: {', '.join(RELATIVE_PERMISSIONS)}"
            )
        # duplicate hatao, order preserve
        return list(dict.fromkeys(v))
