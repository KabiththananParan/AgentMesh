
from pydantic import BaseModel, Field, field_validator

from app.core.agent_vocabulary import (
    AGENT_CAPABILITIES,
    AGENT_PERMISSIONS,
)


class PlannerRequest(BaseModel):
    objective: str = Field(
        min_length=1,
        max_length=5000,
        description="The objective the user wants AgentMesh to accomplish.",
    )


class PlanStep(BaseModel):
    step_number: int = Field(ge=1)
    description: str = Field(min_length=1)
    required_capabilities: list[str] = Field(default_factory=list)
    required_permissions: list[str] = Field(default_factory=list)

    @field_validator("required_capabilities")
    @classmethod
    def validate_capabilities(cls, values):
        invalid = set(values) - AGENT_CAPABILITIES

        if invalid:
            raise ValueError(
                f"Unsupported capabilities: {sorted(invalid)}"
            )

        return values

    @field_validator("required_permissions")
    @classmethod
    def validate_permissions(cls, values):
        invalid = set(values) - AGENT_PERMISSIONS

        if invalid:
            raise ValueError(
                f"Unsupported permissions: {sorted(invalid)}"
            )

        return values


class ExecutionPlan(BaseModel):
    objective: str = Field(min_length=1)
    steps: list[PlanStep] = Field(min_length=1)
    expected_outcome: str = Field(min_length=1)
