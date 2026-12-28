
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, get_current_user
from app.models.user import User
from app.schemas.execution import ExecutionRunResponse
from app.schemas.planner import ExecutionPlan, PlannerRequest
from app.schemas.planner_allocation import PlanAllocation
from app.services.planner import (
    GroqPlannerProvider,
    PlannerOrchestrator,
    PlannerService,
)
from app.services.execution import (
    ExecutionConflictError,
    ExecutionService,
)
from app.services.planner_allocation import allocate_plan

router = APIRouter()


@router.post(
    "/generate",
    response_model=ExecutionPlan,
)
def generate_execution_plan(
    request: PlannerRequest,
    current_user: User = Depends(get_current_user),
):
    planner = PlannerService(
        provider=GroqPlannerProvider()
    )

    return planner.create_plan(request.objective)



@router.post(
    "/generate-and-allocate",
    response_model=PlanAllocation,
)
def generate_and_allocate_plan(
    request: PlannerRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    planner_service = PlannerService(
        provider=GroqPlannerProvider()
    )

    orchestrator = PlannerOrchestrator(
        planner_service=planner_service
    )

    return orchestrator.generate_and_allocate(
        db=db,
        objective=request.objective,
        owner_id=current_user.id,
    )


@router.post(
    "/generate-allocate-and-execute",
    response_model=ExecutionRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def generate_allocate_and_execute(
    request: PlannerRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    planner_service = PlannerService(
        provider=GroqPlannerProvider()
    )
    plan = planner_service.create_plan(request.objective)
    allocation = allocate_plan(
        db=db,
        plan=plan,
        owner_id=current_user.id,
    )
    try:
        return ExecutionService(db).create_execution(
            allocation=allocation,
            owner_id=current_user.id,
            input_context=request.input_context,
        )
    except ExecutionConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
