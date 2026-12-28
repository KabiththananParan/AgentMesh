
from app.database import SessionLocal
from app.models.task import Task, TaskStatus
from app.models.task_assignment import (
    AssignmentStatus,
    TaskAssignment,
)
from app.services.assignment_lifecycle import synchronize_task_status


def test_active_and_failed_assignments():
    db = SessionLocal()

    try:
        task = Task(
            user_id=1,
            title="Active and Failed Assignment Test",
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
                status=AssignmentStatus.IN_PROGRESS,
            ),
            TaskAssignment(
                task_id=task.id,
                agent_id=4,
                role="Researcher",
                status=AssignmentStatus.FAILED,
            ),
        ]

        db.add_all(assignments)
        db.flush()

        updated_task = synchronize_task_status(
            db=db,
            task_id=task.id,
        )

        print(f"Assignment A: {assignments[0].status.value}")
        print(f"Assignment B: {assignments[1].status.value}")
        print(f"Task status: {updated_task.status.value}")

        assert updated_task.status == TaskStatus.IN_PROGRESS, (
            f"Expected IN_PROGRESS, got {updated_task.status.value}"
        )

        print("Active and failed assignment test passed!")

    finally:
        db.rollback()
        db.close()


if __name__ == "__main__":
    test_active_and_failed_assignments()
