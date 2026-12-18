"""SOS ke Pydantic schemas."""
from typing import Optional

from pydantic import BaseModel, Field

OID = r"^[0-9a-fA-F]{24}$"


class SOSTrigger(BaseModel):
    """lat/lng na ho to server last-known location (NurseLiveLocation) use karega."""

    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    message: Optional[str] = None
    patient_id: Optional[str] = Field(default=None, pattern=OID)
