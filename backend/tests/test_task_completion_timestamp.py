
from app.database import SessionLocal
from app.models.task import Task, TaskStatus
from app.models.task_assignment import (
    AssignmentStatus,
    TaskAssignment,
)
from app.services.assignment_lifecycle import synchronize_task_status


def test_task_completion_timestamp():
    db = SessionLocal()

    try:
        task = Task(
            user_id=1,
            title="Task Completion Timestamp Test",
            description="Temporary test task",
            status=TaskStatus.PENDING,
        )

        db.add(task)
        db.flush()

        assignment = TaskAssignment(
            task_id=task.id,
            agent_id=1,
            role="Data Analyst",
            status=AssignmentStatus.COMPLETED,
        )

        db.add(assignment)
        db.flush()

        assert task.completed_at is None

        updated_task = synchronize_task_status(
            db=db,
            task_id=task.id,
        )

        print(f"Task status: {updated_task.status.value}")
        print(f"Completed at: {updated_task.completed_at}")

        assert updated_task.status == TaskStatus.COMPLETED
        assert updated_task.completed_at is not None

        print("Task completion timestamp test passed!")

    finally:
        db.rollback()
        db.close()


if __name__ == "__main__":
    test_task_completion_timestamp()
