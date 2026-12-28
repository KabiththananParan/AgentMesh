
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class ReputationReviewCreate(BaseModel):
    """Schema for submitting an agent reputation review."""

    agent_id: int
    task_id: int

    rating: int = Field(
        ge=1,
        le=5,
    )

    comment: str | None = None


class ReputationReviewResponse(BaseModel):
    """Schema for a stored reputation review."""

    id: int
    agent_id: int
    task_id: int
    reviewer_id: int
    rating: int
    comment: str | None
    created_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
    )


class AgentReputationResponse(BaseModel):
    """Assembled response containing reputation and task metrics."""

    agent_id: int
    score: Decimal = Field(ge=0, le=100)
    total_reviews: int = Field(ge=0)
    successful_tasks: int = Field(ge=0)
    failed_tasks: int = Field(ge=0)
