from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class IdentityChallengeResponse(BaseModel):
    agent_id: int
    challenge: str
    message: str
    expires_at: datetime
    identity_fingerprint: str | None


class IdentityVerifyRequest(BaseModel):
    challenge: str = Field(min_length=32, max_length=128)
    public_key: str = Field(min_length=40, max_length=64)
    signature: str = Field(min_length=80, max_length=100)


class IdentityVerificationResponse(BaseModel):
    agent_id: int
    identity_fingerprint: str
    verified_at: datetime


class SecurityEventResponse(BaseModel):
    id: int
    actor_user_id: int | None
    agent_id: int | None
    event_type: str
    severity: str
    details: dict[str, Any]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
