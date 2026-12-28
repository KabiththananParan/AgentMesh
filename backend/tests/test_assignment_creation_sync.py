
from app.database import SessionLocal
from app.models.user import User
from app.models.task import Task, TaskStatus
from app.models.agent import Agent, AgentStatus
from app.models.task_assignment import TaskAssignment
from app.services.assignment_lifecycle import synchronize_task_status


def test_first_assignment_changes_task_to_planning():
    db = SessionLocal()

    try:
        user = db.query(User).filter(User.id == 1).first()
        agent = (
            db.query(Agent)
            .filter(
                Agent.owner_id == 1,
                Agent.status == AgentStatus.ACTIVE,
            )
            .first()
        )

        assert user is not None, "Test user not found"
        assert agent is not None, "Active test agent not found"

        task = Task(
            user_id=user.id,
            title="Assignment creation sync test",
            description="Temporary test",
            status=TaskStatus.PENDING,
        )

        db.add(task)
        db.flush()

        assignment = TaskAssignment(
            task_id=task.id,
            agent_id=agent.id,
            role="Test worker",
        )

        db.add(assignment)
        db.flush()

        synchronize_task_status(db, task.id)
        db.commit()
        db.refresh(task)

        print(f"Task ID: {task.id}")
        print(f"Task status: {task.status.value}")

        assert task.status == TaskStatus.PLANNING

        print("Assignment synchronization test passed!")

    finally:
        db.rollback()
        db.close()


if __name__ == "__main__":
    test_first_assignment_changes_task_to_planning()
