
from app.database import SessionLocal
from app.models.task import Task, TaskStatus
from app.services.assignment_lifecycle import cancel_task_as_owner


def test_unauthorized_task_cancellation():
    db = SessionLocal()

    try:
        task = Task(
            user_id=1,
            title="Unauthorized Cancellation Test",
            description="Temporary test task",
            status=TaskStatus.PENDING,
        )

        db.add(task)
        db.flush()

        try:
            cancel_task_as_owner(
                db=db,
                task_id=task.id,
                owner_id=3,
            )

            raise AssertionError(
                "Unauthorized user cancelled another user's Task."
            )

        except LookupError as error:
            assert str(error) == "Task not found."

            print("Unauthorized cancellation correctly rejected!")
            print(f"Rejected: {error}")

    finally:
        db.rollback()
        db.close()


if __name__ == "__main__":
    test_unauthorized_task_cancellation()
