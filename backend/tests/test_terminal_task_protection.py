
from app.database import SessionLocal
from app.models.task import TaskStatus
from app.models.task_assignment import AssignmentStatus
from app.services.execution_context import AgentExecutionContext
from app.services.assignment_lifecycle import update_assignment_as_agent


def test_agent_cannot_update_terminal_task():
    db = SessionLocal()

    try:
        context = AgentExecutionContext(
            agent_id=4,
            task_id=5,
            assignment_id=4,
            permissions=frozenset(),
        )

        try:
            update_assignment_as_agent(
                db=db,
                context=context,
                new_status=AssignmentStatus.IN_PROGRESS,
            )

            raise AssertionError(
                "Agent incorrectly updated a terminal Task."
            )

        except ValueError as error:
            expected_message = (
                "Cannot update assignments belonging to a terminal task."
            )

            if str(error) != expected_message:
                raise

            print("Terminal Task agent protection passed!")
            print(f"Rejected: {error}")

    finally:
        db.close()


if __name__ == "__main__":
    test_agent_cannot_update_terminal_task()
