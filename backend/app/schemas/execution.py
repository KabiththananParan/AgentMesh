import json
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.execution import ExecutionStatus, ExecutionStepStatus
from app.schemas.planner_allocation import PlanAllocation


class ExecutionStartRequest(BaseModel):
    allocation: PlanAllocation
    task_id: int | None = Field(default=None, gt=0)
    input_context: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_input_context_size(self):
        try:
            serialized = json.dumps(
                self.input_context,
                allow_nan=False,
                separators=(",", ":"),
            )
        except (TypeError, ValueError) as error:
            raise ValueError(
                "Input context must contain JSON-compatible values."
            ) from error
        if len(serialized.encode("utf-8")) > 2_500_000:
            raise ValueError("Input context exceeds the 2.5 MB limit.")
        return self


class AgentExecutionRequest(BaseModel):
    execution_id: int
    execution_step_id: int
    agent_id: int
    task_id: int
    description: str
    runtime_operation: str | None = None
    runtime_parameters: dict[str, Any] = Field(default_factory=dict)
    input_context: dict[str, Any]
    required_capabilities: list[str]
    required_permissions: list[str]
    granted_permissions: list[str] = Field(default_factory=list)
    idempotency_key: str


class AgentExecutionResult(BaseModel):
    output: Any
    duration_ms: int = Field(ge=0)


class AgentRuntimeResponse(BaseModel):
    success: bool
    output: Any = None
    error_code: str | None = Field(
        default=None,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
    )

    @model_validator(mode="after")
    def require_success_output(self):
        if self.success and "output" not in self.model_fields_set:
            raise ValueError(
                "Successful runtime responses must include output."
            )
        return self


class ExecutionStepResponse(BaseModel):
    id: int
    execution_id: int
    task_assignment_id: int
    agent_id: int
    step_number: int
    description: str
    runtime_operation: str | None
    dependencies: list[int]
    status: ExecutionStepStatus
    input_context: dict[str, Any]
    output: Any | None
    error_details: str | None
    attempt_count: int
    duration_ms: int | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    lease_expires_at: datetime | None
    outcome_unknown: bool

    model_config = ConfigDict(from_attributes=True)


class ExecutionRunResponse(BaseModel):
    id: int
    task_id: int
    status: ExecutionStatus
    objective: str
    expected_outcome: str | None
    plan_snapshot: dict[str, Any]
    input_context: dict[str, Any]
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    heartbeat_at: datetime | None
    lease_expires_at: datetime | None
    updated_at: datetime
    steps: list[ExecutionStepResponse]

    model_config = ConfigDict(from_attributes=True)
