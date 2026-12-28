
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.agent import AgentStatus


class AgentCapabilityResponse(BaseModel):
    """Schema for an agent capability returned by the API."""

    capability: str

    model_config = ConfigDict(
        from_attributes=True,
    )


class AgentPermissionResponse(BaseModel):
    """Schema for an agent permission returned by the API."""

    permission: str

    model_config = ConfigDict(
        from_attributes=True,
    )


class AgentCreate(BaseModel):
    """Schema for agent registration requests."""

    name: str = Field(
        min_length=3,
        max_length=100,
    )

    description: str | None = None

    capabilities: list[str] = Field(
        default_factory=list,
    )

    permissions: list[str] = Field(
        default_factory=list,
    )


class AgentUpdate(BaseModel):
    """Schema for partially updating an agent."""

    name: str | None = Field(
        default=None,
        min_length=3,
        max_length=100,
    )

    description: str | None = None

    capabilities: list[str] | None = None

    permissions: list[str] | None = None


class AgentResponse(BaseModel):
    """Schema for agent data returned by the API."""

    id: int
    owner_id: int
    name: str
    description: str | None
    capabilities: list[AgentCapabilityResponse]
    permissions: list[AgentPermissionResponse]
    status: AgentStatus
    created_at: datetime
    identity_fingerprint: str | None = None
    identity_verified_at: datetime | None = None
    identity_verified: bool = False

    model_config = ConfigDict(
        from_attributes=True,
    )


class AgentDiscoveryResponse(BaseModel):
    """Public schema for agent discovery."""

    id: int
    name: str
    description: str | None
    capabilities: list[AgentCapabilityResponse]
    permissions: list[AgentPermissionResponse]
    status: AgentStatus
    created_at: datetime
    identity_verified: bool = False
    trust_score: float = 0.0
    successful_tasks: int = 0
    failed_tasks: int = 0

    model_config = ConfigDict(
        from_attributes=True,
    )
    
    

class AgentDiscoveryRequest(BaseModel):
    """Requirements used to discover suitable agents."""

    required_capabilities: list[str] = Field(
        default_factory=list,
    )

    required_permissions: list[str] = Field(
        default_factory=list,
    )
