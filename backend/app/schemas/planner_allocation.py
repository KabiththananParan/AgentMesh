from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.planner import (
    PlanStep,
    validate_plan_dependencies,
)


class StepAllocation(BaseModel):
    step: PlanStep
    agent_id: int | None = None
    agent_name: str | None = None
    allocation_status: Literal["allocated", "unallocated"]

    @model_validator(mode="after")
    def validate_agent_allocation(self):
        if self.allocation_status == "allocated":
            if self.agent_id is None or self.agent_name is None:
                raise ValueError(
                    "Allocated steps must include an agent ID and name."
                )
        elif self.allocation_status == "unallocated":
            if self.agent_id is not None or self.agent_name is not None:
                raise ValueError(
                    "Unallocated steps cannot include an agent."
                )
        return self


class PlanAllocation(BaseModel):
    objective: str
    allocations: list[StepAllocation]
    expected_outcome: str | None = None
    total_steps: int = Field(ge=0)
    allocated_steps: int = Field(ge=0)
    unallocated_steps: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_allocation(self):
        if self.total_steps != len(self.allocations):
            raise ValueError("total_steps must match the allocation count.")
        allocated = sum(
            item.allocation_status == "allocated"
            for item in self.allocations
        )
        if self.allocated_steps != allocated:
            raise ValueError("allocated_steps does not match the allocation.")
        if self.unallocated_steps != self.total_steps - allocated:
            raise ValueError(
                "unallocated_steps does not match the allocation."
            )

        validate_plan_dependencies(
            [allocation.step for allocation in self.allocations]
        )
        return self