from pydantic import BaseModel

from app.schemas.planner import PlanStep


class StepAllocation(BaseModel):
    step: PlanStep
    agent_id: int | None = None
    agent_name: str | None = None
    allocation_status: str


class PlanAllocation(BaseModel):
    objective: str
    allocations: list[StepAllocation]
    total_steps: int
    allocated_steps: int
    unallocated_steps: int