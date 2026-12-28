
from app.database import SessionLocal
from app.models.task import Task, TaskStatus
from app.models.task_assignment import (
    AssignmentStatus,
    TaskAssignment,
)
from app.services.assignment_lifecycle import cancel_task_as_owner


def test_task_wide_cancellation():
    db = SessionLocal()

    try:
        task = Task(
            user_id=1,
            title="Task Wide Cancellation Test",
            description="Temporary test task",
            status=TaskStatus.IN_PROGRESS,
        )

        db.add(task)
        db.flush()

        assignments = [
            TaskAssignment(
                task_id=task.id,
                agent_id=1,
                role="Analyst",
                status=AssignmentStatus.ASSIGNED,
            ),
            TaskAssignment(
                task_id=task.id,
                agent_id=4,
                role="Researcher",
                status=AssignmentStatus.IN_PROGRESS,
            ),
            TaskAssignment(
                task_id=task.id,
                agent_id=3,
                role="Reviewer",
                status=AssignmentStatus.COMPLETED,
            ),
        ]

        db.add_all(assignments)
        db.flush()

        cancelled_task = cancel_task_as_owner(
            db=db,
            task_id=task.id,
            owner_id=1,
        )

        db.refresh(assignments[0])
        db.refresh(assignments[1])
        db.refresh(assignments[2])

        print(f"Task status: {cancelled_task.status.value}")
        print(f"Task completed_at: {cancelled_task.completed_at}")

        for index, assignment in enumerate(assignments):
            print(
                f"Assignment {index + 1}: "
                f"{assignment.status.value}, "
                f"completed_at={assignment.completed_at}"
            )

        assert cancelled_task.status == TaskStatus.CANCELLED
        assert cancelled_task.completed_at is not None

        assert assignments[0].status == AssignmentStatus.CANCELLED
        assert assignments[1].status == AssignmentStatus.CANCELLED
        assert assignments[2].status == AssignmentStatus.COMPLETED

        assert assignments[0].completed_at is not None
        assert assignments[1].completed_at is not None

        print("Task-wide cancellation test passed!")

    finally:
        db.rollback()
        db.close()


if __name__ == "__main__":
    test_task_wide_cancellation()
