
from app.database import SessionLocal
from app.models.task import Task, TaskStatus
from app.services.assignment_lifecycle import cancel_task_as_owner


def test_completed_task_cannot_be_cancelled():
    db = SessionLocal()

    try:
        task = Task(
            user_id=1,
            title="Terminal Task Cancellation Test",
            description="Temporary test task",
            status=TaskStatus.COMPLETED,
        )

        db.add(task)
        db.flush()

        try:
            cancel_task_as_owner(
                db=db,
                task_id=task.id,
                owner_id=1,
            )

            raise AssertionError(
                "Completed Task was incorrectly cancelled."
            )

        except ValueError as error:
            expected_message = "Task is already in a terminal state."

            assert str(error) == expected_message

            print("Terminal Task cancellation correctly rejected!")
            print(f"Rejected: {error}")

    finally:
        db.rollback()
        db.close()


if __name__ == "__main__":
    test_completed_task_cannot_be_cancelled()
