
from fastapi.testclient import TestClient

from app.main import app
from app.database import SessionLocal
from app.models.user import User
from app.models.agent import Agent, AgentStatus
from app.models.task import Task

from app.security.token import create_access_token


client = TestClient(app)


def test_assignment_endpoint_updates_task_status():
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

        assert user is not None
        assert agent is not None

        token = create_access_token(user_id=user.id, role=user.role.value if hasattr(user.role, "value") else user.role)

        headers = {
            "Authorization": f"Bearer {token}"
        }

        # Create Task through the API.
        task_response = client.post(
            "/api/v1/tasks/",
            headers=headers,
            json={
                "title": "Endpoint synchronization test",
                "description": "Testing automatic planning status",
            },
        )

        assert task_response.status_code == 201, task_response.text

        task_id = task_response.json()["id"]

        # Assign agent through the API.
        assignment_response = client.post(
            f"/api/v1/tasks/{task_id}/assignments",
            headers=headers,
            json={
                "agent_id": agent.id,
                "role": "Test worker",
                "required_capabilities": [],
                "required_permissions": [],
            },
        )

        assert assignment_response.status_code == 201, assignment_response.text

        result = assignment_response.json()

        print(f"Task ID: {task_id}")
        print(f"Task status: {result['status']}")

        assert result["status"] == "planning"

        print("Assignment endpoint synchronization passed!")

        # Clean up test Task.
        test_task = db.query(Task).filter(Task.id == task_id).first()

        if test_task:
            db.delete(test_task)
            db.commit()

    finally:
        db.close()


if __name__ == "__main__":
    test_assignment_endpoint_updates_task_status()
