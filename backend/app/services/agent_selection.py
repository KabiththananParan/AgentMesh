
from sqlalchemy.orm import Session

from app.models.agent import Agent
from app.services.agent_discovery import discover_and_rank_agents


def select_best_agent(
    db: Session,
    required_capabilities: list[str] | None = None,
    required_permissions: list[str] | None = None,
    owner_id: int | None = None,
) -> Agent | None:
    """
    Select the highest-ranked eligible agent.

    Optionally restrict selection to agents owned by a specific user.
    Returns None when no suitable agent exists.
    """

    candidates = discover_and_rank_agents(
        db=db,
        required_capabilities=required_capabilities,
        required_permissions=required_permissions,
        owner_id=owner_id,
    )

    if not candidates:
        return None

    return candidates[0]
