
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
    total_outcomes: int = Field(ge=0, default=0)
    trust_score: Decimal = Field(ge=0, le=100, default=Decimal("0.00"))
    identity_verified: bool = False
    score_formula: str = (
        "trust_score = 100 * successful_tasks / total_outcomes; "
        "0 when total_outcomes is 0"
    )


class AgentOutcomeResponse(BaseModel):
    id: int
    agent_id: int
    execution_id: int
    task_assignment_id: int
    succeeded: bool
    evidence_digest: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
