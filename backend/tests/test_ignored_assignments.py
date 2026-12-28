
from app.database import SessionLocal
from app.models.task import Task, TaskStatus
from app.models.task_assignment import (
    AssignmentStatus,
    TaskAssignment,
)
from app.services.assignment_lifecycle import synchronize_task_status


def test_rejected_and_cancelled_assignments_are_ignored():
    db = SessionLocal()

    try:
        task = Task(
            user_id=1,
            title="Ignored Assignments Test",
            description="Temporary test task",
            status=TaskStatus.PENDING,
        )

        db.add(task)
        db.flush()

        assignments = [
            TaskAssignment(
                task_id=task.id,
                agent_id=1,
                role="Data Analyst",
                status=AssignmentStatus.COMPLETED,
            ),
            TaskAssignment(
                task_id=task.id,
                agent_id=4,
                role="Researcher",
                status=AssignmentStatus.REJECTED,
            ),
            TaskAssignment(
                task_id=task.id,
                agent_id=3,
                role="Reviewer",
                status=AssignmentStatus.CANCELLED,
            ),
        ]

        db.add_all(assignments)
        db.flush()

        updated_task = synchronize_task_status(
            db=db,
            task_id=task.id,
        )

        for index, assignment in enumerate(assignments):
            print(
                f"Assignment {index + 1}: "
                f"{assignment.status.value}"
            )

        print(f"Task status: {updated_task.status.value}")

        assert updated_task.status == TaskStatus.COMPLETED, (
            f"Expected COMPLETED, got {updated_task.status.value}"
        )

        print("Rejected and cancelled assignment test passed!")

    finally:
        db.rollback()
        db.close()


if __name__ == "__main__":
    test_rejected_and_cancelled_assignments_are_ignored()
