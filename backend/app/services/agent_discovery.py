
from sqlalchemy.orm import Session, selectinload

from app.models.agent import Agent, AgentStatus
from app.services.agent_identity import agent_identity_integrity_is_valid


def discover_suitable_agents(
    db: Session,
    required_capabilities: list[str] | None = None,
    required_permissions: list[str] | None = None,
    owner_id: int | None = None,
) -> list[Agent]:
    required_capabilities = set(required_capabilities or [])
    required_permissions = set(required_permissions or [])

    query = (
        db.query(Agent)
        .options(
            selectinload(Agent.capabilities),
            selectinload(Agent.permissions),
            selectinload(Agent.reputation),
        )
        .filter(Agent.status == AgentStatus.ACTIVE)
    )

    # Restrict discovery to agents owned by a specific user.
    if owner_id is not None:
        query = query.filter(Agent.owner_id == owner_id)

    agents = query.all()

    suitable_agents = []

    for agent in agents:
        if not agent_identity_integrity_is_valid(agent):
            continue

        agent_capabilities = {
            item.capability for item in agent.capabilities
        }
        agent_permissions = {
            item.permission for item in agent.permissions
        }

        if not required_capabilities.issubset(agent_capabilities):
            continue

        if not required_permissions.issubset(agent_permissions):
            continue

        suitable_agents.append(agent)

    return suitable_agents


def rank_agents(
    agents: list[Agent],
    required_capabilities: list[str] | None = None,
) -> list[Agent]:
    required_capabilities = set(required_capabilities or [])

    return sorted(
        agents,
        key=lambda agent: (
            -float(
                agent.trust_score
                if agent.reputation
                else 0
            ),
            -int(agent.identity_verified),
            -float(
                agent.reputation.score
                if agent.reputation
                else 0
            ),
            -(
                agent.reputation.total_reviews
                if agent.reputation
                else 0
            ),
            -len({
                item.capability for item in agent.capabilities
            } - required_capabilities),
            agent.id,
        ),
    )


def discover_and_rank_agents(
    db: Session,
    required_capabilities: list[str] | None = None,
    required_permissions: list[str] | None = None,
    owner_id: int | None = None,
) -> list[Agent]:
    agents = discover_suitable_agents(
        db=db,
        required_capabilities=required_capabilities,
        required_permissions=required_permissions,
        owner_id=owner_id,
    )

    return rank_agents(
        agents=agents,
        required_capabilities=required_capabilities,
    )
