from sqlalchemy import text

from app.core.config import settings
from app.database import SessionLocal
from app.models.agent import Agent, AgentStatus
from app.models.task import Task, TaskStatus
from app.models.task_assignment import AssignmentStatus, TaskAssignment
from app.models.user import User, UserRole


TEST_DATABASE_NAME = "agentmesh_phase9_test"


def main() -> None:
    if settings.db_name != TEST_DATABASE_NAME:
        raise SystemExit(
            f"Refusing to seed database {settings.db_name!r}; "
            f"DB_NAME must be {TEST_DATABASE_NAME!r}."
        )

    with SessionLocal() as db:
        for model in (User, Agent, Task, TaskAssignment):
            if db.query(model).count():
                raise SystemExit(
                    "Refusing to seed a non-empty legacy test database."
                )

        db.add(
            User(
                id=1,
                username="phase9_test_owner",
                email="phase9-test-owner@example.invalid",
                hashed_password="not-used",
                role=UserRole.AGENT_OWNER,
            )
        )
        db.add_all(
            [
                Agent(
                    id=agent_id,
                    owner_id=1,
                    name=f"Phase 9 test agent {agent_id}",
                    description="Isolated legacy test fixture",
                    status=AgentStatus.ACTIVE,
                )
                for agent_id in (1, 2, 3, 4)
            ]
        )
        db.add(
            Task(
                id=5,
                user_id=1,
                title="Legacy task status fixture",
                description="Completed task for legacy assertions",
                status=TaskStatus.COMPLETED,
            )
        )
        db.add(
            TaskAssignment(
                id=4,
                task_id=5,
                agent_id=1,
                role="Test worker",
                status=AssignmentStatus.COMPLETED,
            )
        )
        db.flush()

        for table in ("users", "agents", "tasks", "task_assignments"):
            db.execute(
                text(
                    "SELECT setval("
                    f"pg_get_serial_sequence('{table}', 'id'), "
                    f"(SELECT COALESCE(MAX(id), 1) FROM {table}), true)"
                )
            )
        db.commit()

    print("Seeded isolated legacy test fixtures in agentmesh_phase9_test.")


if __name__ == "__main__":
    main()
