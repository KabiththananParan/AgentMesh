
from sqlalchemy.orm import Session

from app.schemas.planner import ExecutionPlan
from app.schemas.planner_allocation import (
    PlanAllocation,
    StepAllocation,
)
from app.services.agent_selection import select_best_agent


def allocate_plan(
    db: Session,
    plan: ExecutionPlan,
    owner_id: int,
) -> PlanAllocation:
    allocations = []

    for step in plan.steps:
        agent = select_best_agent(
            db=db,
            required_capabilities=step.required_capabilities,
            required_permissions=step.required_permissions,
            owner_id=owner_id,
        )

        if agent is None:
            allocation = StepAllocation(
                step=step,
                allocation_status="unallocated",
            )
        else:
            allocation = StepAllocation(
                step=step,
                agent_id=agent.id,
                agent_name=agent.name,
                allocation_status="allocated",
            )

        allocations.append(allocation)

    allocated_steps = sum(
        allocation.allocation_status == "allocated"
        for allocation in allocations
    )

    return PlanAllocation(
        objective=plan.objective,
        allocations=allocations,
        expected_outcome=plan.expected_outcome,
        total_steps=len(allocations),
        allocated_steps=allocated_steps,
        unallocated_steps=len(allocations) - allocated_steps,
    )
