
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session, selectinload

from app.api.dependencies import get_db, get_current_user
from app.core.agent_vocabulary import (
    AGENT_CAPABILITIES,
    AGENT_PERMISSIONS,
)
from app.models.user import User
from app.models.agent import Agent, AgentStatus
from app.models.agent_capability import AgentCapability
from app.models.agent_permission import AgentPermission
from app.schemas import (
    AgentCreate,
    AgentUpdate,
    AgentResponse,
    AgentDiscoveryResponse,
)
from app.services.agent_discovery import discover_and_rank_agents


router = APIRouter()


@router.post(
    "/register",
    response_model=AgentResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_agent(
    agent_data: AgentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    invalid_capabilities = (
        set(agent_data.capabilities) - AGENT_CAPABILITIES
    )

    invalid_permissions = (
        set(agent_data.permissions) - AGENT_PERMISSIONS
    )

    if invalid_capabilities:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Unsupported agent capabilities.",
                "invalid_capabilities": sorted(invalid_capabilities),
            },
        )

    if invalid_permissions:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Unsupported agent permissions.",
                "invalid_permissions": sorted(invalid_permissions),
            },
        )

    agent = Agent(
        owner_id=current_user.id,
        name=agent_data.name,
        description=agent_data.description,
        capabilities=[
            AgentCapability(capability=capability)
            for capability in agent_data.capabilities
        ],
        permissions=[
            AgentPermission(permission=permission)
            for permission in agent_data.permissions
        ],
    )

    db.add(agent)
    db.commit()
    db.refresh(agent)

    return agent


@router.get(
    "/",
    response_model=list[AgentResponse],
)
def list_my_agents(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    agents = (
        db.query(Agent)
        .options(
            selectinload(Agent.capabilities),
            selectinload(Agent.permissions),
        )
        .filter(
            Agent.owner_id == current_user.id,
            Agent.status != AgentStatus.DELETED,
        )
        .all()
    )

    return agents


@router.get(
    "/discover",
    response_model=list[AgentDiscoveryResponse],
)
def discover_agents(
    capability: str | None = None,
    required_capabilities: list[str] = Query(default=[]),
    required_permissions: list[str] = Query(default=[]),
    db: Session = Depends(get_db),
):
    # Preserve backward compatibility with the old capability parameter.
    capabilities = list(required_capabilities)

    if capability:
        capabilities.append(capability)

    # Remove duplicate requirements.
    capabilities = list(set(capabilities))
    permissions = list(set(required_permissions))

    agents = discover_and_rank_agents(
        db=db,
        required_capabilities=capabilities,
        required_permissions=permissions,
    )

    return agents


@router.get(
    "/{agent_id}",
    response_model=AgentResponse,
)
def get_agent(
    agent_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    agent = (
        db.query(Agent)
        .options(
            selectinload(Agent.capabilities),
            selectinload(Agent.permissions),
        )
        .filter(
            Agent.id == agent_id,
            Agent.owner_id == current_user.id,
            Agent.status != AgentStatus.DELETED,
        )
        .first()
    )

    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found.",
        )

    return agent


@router.patch(
    "/{agent_id}",
    response_model=AgentResponse,
)
def update_agent(
    agent_id: int,
    agent_data: AgentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    agent = (
        db.query(Agent)
        .options(
            selectinload(Agent.capabilities),
            selectinload(Agent.permissions),
        )
        .filter(
            Agent.id == agent_id,
            Agent.owner_id == current_user.id,
            Agent.status != AgentStatus.DELETED,
        )
        .first()
    )

    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found.",
        )

    update_data = agent_data.model_dump(exclude_unset=True)

    # Validate updated capabilities.
    if "capabilities" in update_data:
        if update_data["capabilities"] is not None:
            invalid_capabilities = (
                set(update_data["capabilities"]) - AGENT_CAPABILITIES
            )

            if invalid_capabilities:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail={
                        "message": "Unsupported agent capabilities.",
                        "invalid_capabilities": sorted(invalid_capabilities),
                    },
                )

    # Validate updated permissions.
    if "permissions" in update_data:
        if update_data["permissions"] is not None:
            invalid_permissions = (
                set(update_data["permissions"]) - AGENT_PERMISSIONS
            )

            if invalid_permissions:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail={
                        "message": "Unsupported agent permissions.",
                        "invalid_permissions": sorted(invalid_permissions),
                    },
                )

    if "name" in update_data:
        if update_data["name"] is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Agent name cannot be null.",
            )

        agent.name = update_data["name"]

    if "description" in update_data:
        agent.description = update_data["description"]

    if "capabilities" in update_data:
        if update_data["capabilities"] is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Capabilities must be a list, not null.",
            )

        agent.capabilities.clear()
        db.flush()

        agent.capabilities.extend(
            [
                AgentCapability(capability=capability)
                for capability in update_data["capabilities"]
            ]
        )

    if "permissions" in update_data:
        if update_data["permissions"] is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Permissions must be a list, not null.",
            )

        agent.permissions.clear()
        db.flush()

        agent.permissions.extend(
            [
                AgentPermission(permission=permission)
                for permission in update_data["permissions"]
            ]
        )

    db.commit()
    db.refresh(agent)

    return agent


@router.delete(
    "/{agent_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_agent(
    agent_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    agent = (
        db.query(Agent)
        .filter(
            Agent.id == agent_id,
            Agent.owner_id == current_user.id,
            Agent.status != AgentStatus.DELETED,
        )
        .first()
    )

    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found.",
        )

    agent.status = AgentStatus.DELETED

    db.commit()

    return None
