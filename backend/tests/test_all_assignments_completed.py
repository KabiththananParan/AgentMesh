
from app.database import SessionLocal
from app.models.task import Task, TaskStatus
from app.models.task_assignment import (
    AssignmentStatus,
    TaskAssignment,
)
from app.services.assignment_lifecycle import synchronize_task_status


def test_all_assignments_completed():
    db = SessionLocal()

    try:
        task = Task(
            user_id=1,
            title="All Assignments Completed Test",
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
                status=AssignmentStatus.COMPLETED,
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

        assert updated_task.status == TaskStatus.COMPLETED, (
            f"Expected COMPLETED, got {updated_task.status.value}"
        )

        print("All assignments completed test passed!")

    finally:
        db.rollback()
        db.close()


if __name__ == "__main__":
    test_all_assignments_completed()
