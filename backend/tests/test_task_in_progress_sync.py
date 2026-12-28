
from app.database import SessionLocal
from app.models.user import User
from app.models.agent import Agent, AgentStatus
from app.models.task import Task, TaskStatus
from app.models.task_assignment import TaskAssignment, AssignmentStatus
from app.services.execution_context import create_agent_execution_context
from app.services.assignment_lifecycle import update_assignment_as_agent


def test_in_progress_task_sync():
    db = SessionLocal()

    try:
        user = db.query(User).filter(User.id == 1).first()
        agent = db.query(Agent).filter(
            Agent.owner_id == user.id,
            Agent.status == AgentStatus.ACTIVE,
        ).first()

        assert user is not None
        assert agent is not None

        task = Task(
            user_id=user.id,
            title="In progress synchronization test",
            description="Temporary test task",
            status=TaskStatus.PLANNING,
        )
        db.add(task)
        db.flush()

        assignment = TaskAssignment(
            task_id=task.id,
            agent_id=agent.id,
            role="Test worker",
            status=AssignmentStatus.ASSIGNED,
        )
        db.add(assignment)
        db.commit()

        context = create_agent_execution_context(
            db=db,
            assignment_id=assignment.id,
        )

        update_assignment_as_agent(
            db=db,
            context=context,
            new_status=AssignmentStatus.ACCEPTED,
        )

        assignment = update_assignment_as_agent(
            db=db,
            context=context,
            new_status=AssignmentStatus.IN_PROGRESS,
        )

        db.refresh(task)

        assert assignment.status == AssignmentStatus.IN_PROGRESS
        assert task.status == TaskStatus.IN_PROGRESS

        print("Task IN_PROGRESS synchronization passed!")

    finally:
        db.rollback()
        db.close()


if __name__ == "__main__":
    test_in_progress_task_sync()
