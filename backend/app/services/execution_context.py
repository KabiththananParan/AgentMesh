
from dataclasses import dataclass

from sqlalchemy.orm import Session, joinedload

from app.models.agent import Agent, AgentStatus
from app.models.task_assignment import (
    AssignmentStatus,
    TaskAssignment,
)


@dataclass(frozen=True)
class AgentExecutionContext:
    """
    Trusted execution identity for an agent working on an assignment.
    """

    agent_id: int
    task_id: int
    assignment_id: int
    permissions: frozenset[str]


def create_agent_execution_context(
    db: Session,
    assignment_id: int,
) -> AgentExecutionContext:
    """
    Construct a trusted execution context from an existing assignment.

    This function is intended for trusted backend services only.
    """

    assignment = (
        db.query(TaskAssignment)
        .options(
            joinedload(TaskAssignment.agent)
            .joinedload(Agent.permissions)
        )
        .filter(TaskAssignment.id == assignment_id)
        .first()
    )

    if assignment is None:
        raise ValueError("Assignment not found.")

    if assignment.agent.status != AgentStatus.ACTIVE:
        raise ValueError("Agent is not active.")

    allowed_statuses = {
        AssignmentStatus.ASSIGNED,
        AssignmentStatus.ACCEPTED,
        AssignmentStatus.IN_PROGRESS,
    }

    if assignment.status not in allowed_statuses:
        raise ValueError("Assignment is not eligible for execution.")

    permissions = frozenset(
        permission.permission
        for permission in assignment.agent.permissions
    )

    return AgentExecutionContext(
        agent_id=assignment.agent_id,
        task_id=assignment.task_id,
        assignment_id=assignment.id,
        permissions=permissions,
    )
