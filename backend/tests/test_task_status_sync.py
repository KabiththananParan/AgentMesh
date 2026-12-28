
from app.database import SessionLocal
from app.models.task import Task, TaskStatus
from app.models.task_assignment import (
    AssignmentStatus,
    TaskAssignment,
)
from app.services.assignment_lifecycle import synchronize_task_status


def test_task_status_sync():
    db = SessionLocal()

    try:
        # Find Task 5 and its assignment.
        task = db.query(Task).filter(Task.id == 5).first()

        assert task is not None, "Task 5 not found."

        assignment = (
            db.query(TaskAssignment)
            .filter(
                TaskAssignment.task_id == task.id,
                TaskAssignment.id == 4,
            )
            .first()
        )

        assert assignment is not None, "Assignment 4 not found."

        print(f"Initial task status: {task.status.value}")
        print(f"Assignment status: {assignment.status.value}")

        # Synchronize task status.
        synchronized_task = synchronize_task_status(
            db=db,
            task_id=task.id,
        )

        db.commit()
        db.refresh(synchronized_task)

        print(f"Synchronized task status: {synchronized_task.status.value}")

        assert synchronized_task.status == TaskStatus.COMPLETED

        print("Task status synchronization test passed!")

    finally:
        db.close()


if __name__ == "__main__":
    test_task_status_sync()
