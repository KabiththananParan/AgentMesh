from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.agent import Agent
from app.models.agent_outcome import AgentOutcome
from app.models.agent_reputation import AgentReputation
from app.models.user import User, UserRole
from app.schemas.reputation import (
    AgentOutcomeResponse,
    AgentReputationResponse,
)


router = APIRouter()


def _owned_or_admin_agent(
    db: Session,
    agent_id: int,
    current_user: User,
) -> Agent:
    agent = db.query(Agent).filter(Agent.id == agent_id).first()
    if (
        agent is None
        or (
            agent.owner_id != current_user.id
            and current_user.role != UserRole.ADMIN
        )
    ):
        raise HTTPException(status_code=404, detail="Agent not found.")
    return agent


@router.get(
    "/agents/{agent_id}",
    response_model=AgentReputationResponse,
)
def get_agent_reputation(
    agent_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    agent = _owned_or_admin_agent(db, agent_id, current_user)
    reputation = (
        db.query(AgentReputation)
        .filter(AgentReputation.agent_id == agent_id)
        .first()
    )
    successful_tasks = reputation.successful_tasks if reputation else 0
    failed_tasks = reputation.failed_tasks if reputation else 0
    total_outcomes = successful_tasks + failed_tasks
    score = reputation.score if reputation else 0
    return AgentReputationResponse(
        agent_id=agent.id,
        score=score,
        total_reviews=reputation.total_reviews if reputation else 0,
        successful_tasks=successful_tasks,
        failed_tasks=failed_tasks,
        total_outcomes=total_outcomes,
        trust_score=reputation.trust_score if reputation else 0,
        identity_verified=agent.identity_verified,
    )


@router.get(
    "/agents/{agent_id}/outcomes",
    response_model=list[AgentOutcomeResponse],
)
def list_agent_outcomes(
    agent_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _owned_or_admin_agent(db, agent_id, current_user)
    return (
        db.query(AgentOutcome)
        .filter(AgentOutcome.agent_id == agent_id)
        .order_by(AgentOutcome.created_at.desc(), AgentOutcome.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )