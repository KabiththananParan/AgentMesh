
from app.database import SessionLocal
from app.models.task import Task, TaskStatus
from app.models.task_assignment import (
    AssignmentStatus,
    TaskAssignment,
)
from app.services.assignment_lifecycle import synchronize_task_status


def test_task_failure_timestamp():
    db = SessionLocal()

    try:
        task = Task(
            user_id=1,
            title="Task Failure Timestamp Test",
            description="Temporary test task",
            status=TaskStatus.PENDING,
        )

        db.add(task)
        db.flush()

        assignment = TaskAssignment(
            task_id=task.id,
            agent_id=1,
            role="Data Analyst",
            status=AssignmentStatus.FAILED,
        )

        db.add(assignment)
        db.flush()

        updated_task = synchronize_task_status(
            db=db,
            task_id=task.id,
        )

        print(f"Task status: {updated_task.status.value}")
        print(f"Completed at: {updated_task.completed_at}")

        assert updated_task.status == TaskStatus.FAILED
        assert updated_task.completed_at is not None

        print("Task failure timestamp test passed!")

    finally:
        db.rollback()
        db.close()


if __name__ == "__main__":
    test_task_failure_timestamp()
