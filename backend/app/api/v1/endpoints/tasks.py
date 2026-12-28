
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.api.dependencies import get_db, get_current_user
from app.models.user import User
from app.models.task import Task, TaskStatus
from app.models.agent import Agent, AgentStatus
from app.models.task_assignment import TaskAssignment
from app.schemas import (
    TaskCreate,
    TaskUpdate,
    TaskResponse,
    TaskAssignmentCreate,
    TaskAutomaticAssignmentCreate,
)

from app.services.agent_selection import select_best_agent

from app.services.assignment_lifecycle import (
    cancel_assignment_as_owner,
    cancel_task_as_owner,
    synchronize_task_status,
)


router = APIRouter()


@router.post(
    "/",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_task(
    task_data: TaskCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    task = Task(
        user_id=current_user.id,
        title=task_data.title,
        description=task_data.description,
    )

    try:
        db.add(task)
        db.commit()
        db.refresh(task)
    except Exception:
        db.rollback()
        raise

    return task


@router.get("/", response_model=list[TaskResponse])
def list_my_tasks(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tasks = (
        db.query(Task)
        .options(selectinload(Task.assignments))
        .filter(Task.user_id == current_user.id)
        .all()
    )

    return tasks


@router.get("/{task_id}", response_model=TaskResponse)
def get_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    task = (
        db.query(Task)
        .options(selectinload(Task.assignments))
        .filter(
            Task.id == task_id,
            Task.user_id == current_user.id,
        )
        .first()
    )

    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found.",
        )

    return task


@router.patch("/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: int,
    task_data: TaskUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    task = (
        db.query(Task)
        .filter(
            Task.id == task_id,
            Task.user_id == current_user.id,
        )
        .first()
    )

    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found.",
        )

    update_data = task_data.model_dump(exclude_unset=True)

    for field, value in update_data.items():
        if value is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{field} cannot be null.",
            )

        setattr(task, field, value)

    try:
        db.commit()
        db.refresh(task)
    except Exception:
        db.rollback()
        raise

    return task


@router.delete(
    "/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    task = (
        db.query(Task)
        .filter(
            Task.id == task_id,
            Task.user_id == current_user.id,
        )
        .first()
    )

    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found.",
        )

    try:
        db.delete(task)
        db.commit()
    except Exception:
        db.rollback()
        raise

    return None


@router.post(
    "/{task_id}/assignments",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
)
def assign_agent_to_task(
    task_id: int,
    assignment_data: TaskAssignmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # 1. Lock and verify the parent Task first.
    task = (
        db.query(Task)
        .filter(
            Task.id == task_id,
            Task.user_id == current_user.id,
        )
        .with_for_update()
        .first()
    )

    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found.",
        )

    # 2. Prevent assignments to terminal Tasks.
    if task.status in {
        TaskStatus.COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot assign agents to a terminal task.",
        )

    # 3. Verify agent ownership and active status.
    agent = (
        db.query(Agent)
        .options(
            selectinload(Agent.capabilities),
            selectinload(Agent.permissions),
        )
        .filter(
            Agent.id == assignment_data.agent_id,
            Agent.owner_id == current_user.id,
            Agent.status == AgentStatus.ACTIVE,
        )
        .first()
    )

    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active agent not found.",
        )

    # 4. Validate required capabilities.
    agent_capabilities = {
        capability.capability
        for capability in agent.capabilities
    }

    missing_capabilities = (
        set(assignment_data.required_capabilities)
        - agent_capabilities
    )

    if missing_capabilities:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "message": "Agent does not have all required capabilities.",
                "missing_capabilities": sorted(missing_capabilities),
            },
        )

    # 5. Validate required permissions.
    agent_permissions = {
        permission.permission
        for permission in agent.permissions
    }

    missing_permissions = (
        set(assignment_data.required_permissions)
        - agent_permissions
    )

    if missing_permissions:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "message": "Agent does not have all required permissions.",
                "missing_permissions": sorted(missing_permissions),
            },
        )

    # 6. Prevent duplicate assignments.
    existing_assignment = (
        db.query(TaskAssignment)
        .filter(
            TaskAssignment.task_id == task.id,
            TaskAssignment.agent_id == agent.id,
        )
        .first()
    )

    if existing_assignment is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Agent is already assigned to this task.",
        )

    # 7. Create the assignment and synchronize Task status.
    assignment = TaskAssignment(
        task_id=task.id,
        agent_id=agent.id,
        role=assignment_data.role,
    )

    try:
        db.add(assignment)
        db.flush()

        synchronize_task_status(db, task.id)

        db.commit()

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Agent is already assigned to this task.",
        )

    except Exception:
        db.rollback()
        raise

    # 8. Return the updated Task with assignments.
    updated_task = (
        db.query(Task)
        .options(selectinload(Task.assignments))
        .filter(Task.id == task.id)
        .first()
    )

    return updated_task


@router.patch(
    "/{task_id}/assignments/{assignment_id}/cancel",
)
def cancel_task_assignment(
    task_id: int,
    assignment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        cancelled_assignment = cancel_assignment_as_owner(
            db=db,
            task_id=task_id,
            assignment_id=assignment_id,
            owner_id=current_user.id,
        )

        return {
            "message": "Assignment cancelled successfully.",
            "assignment_id": cancelled_assignment.id,
            "task_id": cancelled_assignment.task_id,
            "agent_id": cancelled_assignment.agent_id,
            "status": cancelled_assignment.status.value,
            "completed_at": cancelled_assignment.completed_at,
        }

    except LookupError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assignment not found.",
        )

    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        )


@router.patch("/{task_id}/cancel")
def cancel_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        cancelled_task = cancel_task_as_owner(
            db=db,
            task_id=task_id,
            owner_id=current_user.id,
        )

        return {
            "message": "Task cancelled successfully.",
            "task_id": cancelled_task.id,
            "status": cancelled_task.status.value,
            "completed_at": cancelled_task.completed_at,
        }

    except LookupError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found.",
        )

    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        )



@router.post(
    "/{task_id}/assignments/automatic",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
)
def automatically_assign_agent_to_task(
    task_id: int,
    assignment_data: TaskAutomaticAssignmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # 1. Lock and verify the parent Task first.
    task = (
        db.query(Task)
        .filter(
            Task.id == task_id,
            Task.user_id == current_user.id,
        )
        .with_for_update()
        .first()
    )

    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found.",
        )

    # 2. Prevent assignments to terminal Tasks.
    if task.status in {
        TaskStatus.COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot assign agents to a terminal task.",
        )

    # 3. Automatically select the highest-ranked eligible agent.
    agent = select_best_agent(
        db=db,
        required_capabilities=assignment_data.required_capabilities,
        required_permissions=assignment_data.required_permissions,
        owner_id=current_user.id,
    )

    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No eligible agent found for this task.",
        )

    # 4. Prevent duplicate assignments.
    existing_assignment = (
        db.query(TaskAssignment)
        .filter(
            TaskAssignment.task_id == task.id,
            TaskAssignment.agent_id == agent.id,
        )
        .first()
    )

    if existing_assignment is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Selected agent is already assigned to this task.",
        )

    # 5. Create the assignment and synchronize Task status.
    assignment = TaskAssignment(
        task_id=task.id,
        agent_id=agent.id,
        role=assignment_data.role,
    )

    try:
        db.add(assignment)
        db.flush()

        synchronize_task_status(db, task.id)

        db.commit()

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Agent is already assigned to this task.",
        )

    except Exception:
        db.rollback()
        raise

    # 6. Return the updated Task with assignments.
    updated_task = (
        db.query(Task)
        .options(selectinload(Task.assignments))
        .filter(Task.id == task.id)
        .first()
    )

    return updated_task


