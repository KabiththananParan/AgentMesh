
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.task import Task, TaskStatus
from app.models.task_assignment import (
    AssignmentStatus,
    TaskAssignment,
)
from app.services.execution_context import AgentExecutionContext


ALLOWED_TRANSITIONS = {
    AssignmentStatus.ASSIGNED: {
        AssignmentStatus.ACCEPTED,
        AssignmentStatus.REJECTED,
        AssignmentStatus.CANCELLED,
    },
    AssignmentStatus.ACCEPTED: {
        AssignmentStatus.IN_PROGRESS,
        AssignmentStatus.FAILED,
        AssignmentStatus.CANCELLED,
    },
    AssignmentStatus.IN_PROGRESS: {
        AssignmentStatus.COMPLETED,
        AssignmentStatus.FAILED,
        AssignmentStatus.CANCELLED,
    },
    AssignmentStatus.COMPLETED: set(),
    AssignmentStatus.FAILED: set(),
    AssignmentStatus.REJECTED: set(),
    AssignmentStatus.CANCELLED: set(),
}


TERMINAL_TASK_STATUSES = {
    TaskStatus.COMPLETED,
    TaskStatus.FAILED,
    TaskStatus.CANCELLED,
}


def validate_assignment_transition(
    current_status: AssignmentStatus,
    new_status: AssignmentStatus,
) -> None:
    """Validate whether an assignment can transition to a new status."""

    allowed_statuses = ALLOWED_TRANSITIONS.get(current_status, set())

    if new_status not in allowed_statuses:
        raise ValueError(
            f"Invalid assignment transition: "
            f"{current_status.value} -> {new_status.value}"
        )



def synchronize_task_status(
    db: Session,
    task_id: int,
) -> Task:
    """Synchronize parent Task status based on its assignments."""

    task = (
        db.query(Task)
        .filter(Task.id == task_id)
        .with_for_update()
        .first()
    )

    if task is None:
        raise LookupError("Task not found.")

    if task.status in TERMINAL_TASK_STATUSES:
        return task

    assignments = (
        db.query(TaskAssignment)
        .filter(TaskAssignment.task_id == task_id)
        .all()
    )

    if not assignments:
        task.status = TaskStatus.PLANNING
        return task

    eligible_assignments = [
        assignment
        for assignment in assignments
        if assignment.status not in {
            AssignmentStatus.REJECTED,
            AssignmentStatus.CANCELLED,
        }
    ]

    if not eligible_assignments:
        task.status = TaskStatus.PLANNING
        return task

    statuses = {
        assignment.status
        for assignment in eligible_assignments
    }

    # Every eligible assignment has completed.
    if statuses == {AssignmentStatus.COMPLETED}:
        task.status = TaskStatus.COMPLETED

    # Every eligible assignment is terminal and at least one failed.
    elif statuses.issubset({
        AssignmentStatus.COMPLETED,
        AssignmentStatus.FAILED,
    }) and AssignmentStatus.FAILED in statuses:
        task.status = TaskStatus.FAILED

    # Execution has started, or previously started and is still active.
    elif (
        TaskStatus.IN_PROGRESS == task.status
        or statuses.intersection({
            AssignmentStatus.IN_PROGRESS,
            AssignmentStatus.COMPLETED,
            AssignmentStatus.FAILED,
        })
    ):
        task.status = TaskStatus.IN_PROGRESS

    else:
        task.status = TaskStatus.PLANNING

    if (
        task.status in {
            TaskStatus.COMPLETED,
            TaskStatus.FAILED,
        }
        and task.completed_at is None
    ):
        task.completed_at = datetime.now(timezone.utc)

    return task



def update_assignment_as_agent(
    db: Session,
    context: AgentExecutionContext,
    new_status: AssignmentStatus,
) -> TaskAssignment:
    """Update an assignment using a trusted internal agent context."""

    # 1. Lock the parent Task first.
    task = (
        db.query(Task)
        .filter(Task.id == context.task_id)
        .with_for_update()
        .first()
    )

    if task is None:
        raise LookupError("Task not found.")

    # 2. Prevent lifecycle updates on terminal Tasks.
    if task.status in TERMINAL_TASK_STATUSES:
        raise ValueError(
            "Cannot update assignments belonging to a terminal task."
        )

    # 3. Lock the Assignment after locking its parent Task.
    assignment = (
        db.query(TaskAssignment)
        .filter(
            TaskAssignment.id == context.assignment_id,
            TaskAssignment.task_id == context.task_id,
            TaskAssignment.agent_id == context.agent_id,
        )
        .with_for_update()
        .first()
    )

    if assignment is None:
        raise PermissionError(
            "Agent execution context does not match the assignment."
        )

    if new_status == AssignmentStatus.CANCELLED:
        raise PermissionError("Agents cannot cancel assignments.")

    # 4. Validate and update the Assignment.
    validate_assignment_transition(
        assignment.status,
        new_status,
    )

    assignment.status = new_status

    if new_status in {
        AssignmentStatus.COMPLETED,
        AssignmentStatus.FAILED,
        AssignmentStatus.REJECTED,
    }:
        assignment.completed_at = datetime.now(timezone.utc)

    # 5. Synchronize parent Task.
    synchronize_task_status(db, assignment.task_id)

    # 6. Commit both changes together.
    try:
        db.commit()
        db.refresh(assignment)
    except Exception:
        db.rollback()
        raise

    return assignment



def cancel_assignment_as_owner(
    db: Session,
    task_id: int,
    assignment_id: int,
    owner_id: int,
) -> TaskAssignment:
    """Cancel an assignment when requested by its task owner."""

    # 1. Lock and verify the parent Task first.
    task = (
        db.query(Task)
        .filter(
            Task.id == task_id,
            Task.user_id == owner_id,
        )
        .with_for_update()
        .first()
    )

    if task is None:
        raise LookupError("Task not found.")

    # 2. Prevent cancellation on terminal Tasks.
    if task.status in TERMINAL_TASK_STATUSES:
        raise ValueError(
            "Cannot cancel assignments belonging to a terminal task."
        )

    # 3. Lock the Assignment after locking the parent Task.
    assignment = (
        db.query(TaskAssignment)
        .filter(
            TaskAssignment.id == assignment_id,
            TaskAssignment.task_id == task_id,
        )
        .with_for_update()
        .first()
    )

    if assignment is None:
        raise LookupError("Assignment not found.")

    # 4. Validate the transition.
    validate_assignment_transition(
        assignment.status,
        AssignmentStatus.CANCELLED,
    )

    # 5. Update the Assignment.
    assignment.status = AssignmentStatus.CANCELLED
    assignment.completed_at = datetime.now(timezone.utc)

    # 6. Synchronize the parent Task.
    synchronize_task_status(db, task_id)

    # 7. Commit both changes together.
    try:
        db.commit()
        db.refresh(assignment)
    except Exception:
        db.rollback()
        raise

    return assignment


def cancel_task_as_owner(
    db: Session,
    task_id: int,
    owner_id: int,
) -> Task:
    """Cancel an entire Task and its remaining active assignments."""

    # Lock and verify Task ownership.
    task = (
        db.query(Task)
        .filter(
            Task.id == task_id,
            Task.user_id == owner_id,
        )
        .with_for_update()
        .first()
    )

    if task is None:
        raise LookupError("Task not found.")

    # Prevent cancellation of an already terminal Task.
    if task.status in TERMINAL_TASK_STATUSES:
        raise ValueError("Task is already in a terminal state.")

    # Lock all assignments belonging to this Task.
    assignments = (
        db.query(TaskAssignment)
        .filter(TaskAssignment.task_id == task_id)
        .with_for_update()
        .all()
    )

    now = datetime.now(timezone.utc)

    # Cancel assignments that have not reached a terminal state.
    cancellable_statuses = {
        AssignmentStatus.ASSIGNED,
        AssignmentStatus.ACCEPTED,
        AssignmentStatus.IN_PROGRESS,
    }

    for assignment in assignments:
        if assignment.status in cancellable_statuses:
            assignment.status = AssignmentStatus.CANCELLED
            assignment.completed_at = now

    # Cancel the parent Task.
    task.status = TaskStatus.CANCELLED
    task.completed_at = now

    try:
        db.commit()
        db.refresh(task)
    except Exception:
        db.rollback()
        raise

    return task
