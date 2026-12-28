
from fastapi import APIRouter, Depends

from app.api.dependencies import get_db, get_current_user
from app.models.user import User
from app.schemas.planner import PlannerRequest, ExecutionPlan
from app.services.planner import (
    GroqPlannerProvider,
    PlannerService,
    PlannerOrchestrator,
)

from sqlalchemy.orm import Session

from app.schemas.planner_allocation import PlanAllocation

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
