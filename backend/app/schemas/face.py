"""Face attendance ke Pydantic schemas."""
from typing import Literal, Optional

from pydantic import BaseModel, Field


class FaceEnrollRequest(BaseModel):
    """Bilkul 6 images — kam/zyada dono 422 (no aliases, no partial)."""

    images: list[str] = Field(min_length=6, max_length=6)


class FacePunchRequest(BaseModel):
    """action STRICTLY "in" | "out" — "punch_in" jaise aliases 422."""

    action: Literal["in", "out"]
    image: str = Field(min_length=1)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    accuracy: Optional[float] = Field(default=None, ge=0)
    address: Optional[str] = None
