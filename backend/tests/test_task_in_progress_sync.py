
from app.database import SessionLocal
from app.models.task import Task, TaskStatus
from app.models.task_assignment import AssignmentStatus
from app.services.execution_context import create_agent_execution_context
from app.services.assignment_lifecycle import update_assignment_as_agent


def test_in_progress_task_sync():
    db = SessionLocal()

    try:
        task_id = 6
        assignment_id = 5

        context = create_agent_execution_context(
            db=db,
            assignment_id=assignment_id,
        )

        # Agent accepts the assignment.
        update_assignment_as_agent(
            db=db,
            context=context,
            new_status=AssignmentStatus.ACCEPTED,
        )

        # Agent starts execution.
        assignment = update_assignment_as_agent(
            db=db,
            context=context,
            new_status=AssignmentStatus.IN_PROGRESS,
        )

        db.refresh(assignment)

        task = db.query(Task).filter(Task.id == task_id).first()

        assert assignment.status == AssignmentStatus.IN_PROGRESS
        assert task.status == TaskStatus.IN_PROGRESS

        print("Task IN_PROGRESS synchronization passed!")
        print(f"Task ID: {task.id}")
        print(f"Assignment ID: {assignment.id}")
        print(f"Assignment status: {assignment.status.value}")
        print(f"Task status: {task.status.value}")

    finally:
        db.close()


if __name__ == "__main__":
    test_in_progress_task_sync()
