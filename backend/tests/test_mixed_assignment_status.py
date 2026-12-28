from app.database import SessionLocal
from app.models.task import Task, TaskStatus
from app.models.task_assignment import (
    AssignmentStatus,
    TaskAssignment,
)
from app.services.assignment_lifecycle import synchronize_task_status


def test_completed_and_failed_assignments():
    db = SessionLocal()

    try:
        task = Task(
            user_id=1,
            title="Mixed Assignment Status Test",
            description="Temporary test task",
            status=TaskStatus.PENDING,
        )

        db.add(task)
        db.flush()

        completed_assignment = TaskAssignment(
            task_id=task.id,
            agent_id=1,
            role="Data Analyst",
            status=AssignmentStatus.COMPLETED,
        )

        failed_assignment = TaskAssignment(
            task_id=task.id,
            agent_id=4,
            role="Researcher",
            status=AssignmentStatus.FAILED,
        )

        db.add_all([
            completed_assignment,
            failed_assignment,
        ])

        db.flush()

        updated_task = synchronize_task_status(
            db=db,
            task_id=task.id,
        )

        print(f"Assignment A: {completed_assignment.status.value}")
        print(f"Assignment B: {failed_assignment.status.value}")
        print(f"Task status: {updated_task.status.value}")

        assert updated_task.status == TaskStatus.FAILED, (
            f"Expected FAILED, got {updated_task.status.value}"
        )

        print("Mixed assignment status synchronization passed!")

    finally:
        db.rollback()
        db.close()


if __name__ == "__main__":
    test_completed_and_failed_assignments()