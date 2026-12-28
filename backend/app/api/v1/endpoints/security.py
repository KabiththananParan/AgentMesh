from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.agent import Agent
from app.models.security_event import SecurityEvent
from app.models.user import User, UserRole
from app.schemas.security import (
    IdentityChallengeResponse,
    IdentityVerificationResponse,
    IdentityVerifyRequest,
    SecurityEventResponse,
)
from app.services.agent_identity import (
    AgentIdentityConflictError,
    AgentIdentityNotFoundError,
    AgentIdentityVerificationError,
    issue_identity_challenge,
    verify_agent_identity,
)


router = APIRouter()


@router.post(
    "/agents/{agent_id}/identity/challenge",
    response_model=IdentityChallengeResponse,
)
def create_identity_challenge(
    agent_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return issue_identity_challenge(
            db,
            agent_id=agent_id,
            owner_id=current_user.id,
        )
    except AgentIdentityNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post(
    "/agents/{agent_id}/identity/verify",
    response_model=IdentityVerificationResponse,
)
def verify_identity(
    agent_id: int,
    request: IdentityVerifyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return verify_agent_identity(
            db,
            agent_id=agent_id,
            owner_id=current_user.id,
            challenge=request.challenge,
            public_key_base64=request.public_key,
            signature_base64=request.signature,
        )
    except AgentIdentityNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except AgentIdentityConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except AgentIdentityVerificationError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get(
    "/events",
    response_model=list[SecurityEventResponse],
)
def list_security_events(
    agent_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(SecurityEvent)
    if current_user.role != UserRole.ADMIN:
        owned_agent_ids = select(Agent.id).where(
            Agent.owner_id == current_user.id
        )
        query = query.filter(
            or_(
                SecurityEvent.actor_user_id == current_user.id,
                SecurityEvent.agent_id.in_(owned_agent_ids),
            )
        )
    if agent_id is not None:
        query = query.filter(SecurityEvent.agent_id == agent_id)
    return (
        query.order_by(SecurityEvent.created_at.desc(), SecurityEvent.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )