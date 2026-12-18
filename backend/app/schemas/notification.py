"""Notification ke Pydantic schemas."""
from typing import Optional

from pydantic import BaseModel, Field, field_validator

OID = r"^[0-9a-fA-F]{24}$"
ROLES = ["ADMIN", "NURSE", "DOCTOR", "PATIENT", "RELATIVE", "STAFF"]


class TokenRegister(BaseModel):
    token: str = Field(min_length=10)
    platform: Optional[str] = None  # free string: android|ios|web


class BroadcastIn(BaseModel):
    """Target: roles[] ya user_ids[] (dono khali = SABHI logged-in users)."""

    title: str = Field(min_length=1)
    body: str = Field(min_length=1)
    data: Optional[dict] = None
    roles: Optional[list[str]] = None
    user_ids: Optional[list[str]] = None

    @field_validator("roles")
    @classmethod
    def _valid_roles(cls, v):
        if v is None:
            return v
        unknown = [r for r in v if r not in ROLES]
        if unknown:
            raise ValueError(f"Unknown roles: {', '.join(unknown)}")
        return v
