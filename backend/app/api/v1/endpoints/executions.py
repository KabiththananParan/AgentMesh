from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.user import User
from app.schemas.execution import (
    ExecutionRunResponse,
    ExecutionStartRequest,
    ExecutionStepResponse,
)
from app.services.execution import (
    ExecutionConflictError,
    ExecutionNotFoundError,
    ExecutionService,
)


router = APIRouter()


@router.post(
    "/",
    response_model=ExecutionRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_execution(
    request: ExecutionStartRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return ExecutionService(db).create_execution(
            allocation=request.allocation,
            owner_id=current_user.id,
            task_id=request.task_id,
            input_context=request.input_context,
        )
    except ExecutionNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except ExecutionConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error


@router.get(
    "/",
    response_model=list[ExecutionRunResponse],
)
def list_executions(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return ExecutionService(db).list_executions(
        owner_id=current_user.id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{execution_id}",
    response_model=ExecutionRunResponse,
)
def get_execution(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return ExecutionService(db).get_execution(
            execution_id=execution_id,
            owner_id=current_user.id,
        )
    except ExecutionNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error


@router.get(
    "/{execution_id}/steps",
    response_model=list[ExecutionStepResponse],
)
def list_execution_steps(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        run = ExecutionService(db).get_execution(
            execution_id=execution_id,
            owner_id=current_user.id,
        )
        return sorted(run.steps, key=lambda step: step.step_number)
    except ExecutionNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error


@router.post(
    "/{execution_id}/cancel",
    response_model=ExecutionRunResponse,
)
def cancel_execution(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return ExecutionService(db).cancel_execution(
            execution_id=execution_id,
            owner_id=current_user.id,
        )
    except ExecutionNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except ExecutionConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except LookupError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Execution task not found.",
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error


@router.post(
    "/{execution_id}/recover",
    response_model=ExecutionRunResponse,
)
def recover_execution(
    execution_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return ExecutionService(db).recover_execution(
            execution_id=execution_id,
            owner_id=current_user.id,
        )
    except ExecutionNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except ExecutionConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error


@router.post(
    "/{execution_id}/steps/{step_id}/retry",
    response_model=ExecutionRunResponse,
)
def retry_execution_step(
    execution_id: int,
    step_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return ExecutionService(db).retry_failed_step(
            execution_id=execution_id,
            step_id=step_id,
            owner_id=current_user.id,
        )
    except ExecutionNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except ExecutionConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
