
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.task import TaskStatus
from app.models.task_assignment import AssignmentStatus


class TaskCreate(BaseModel):
    """Schema for task creation requests."""

    title: str = Field(
        min_length=1,
        max_length=255,
    )

    description: str


class TaskUpdate(BaseModel):
    """Schema for partially updating a task."""

    title: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )
    description: str | None = None

class TaskAssignmentResponse(BaseModel):
    """Schema for an agent's task assignment."""

    id: int
    agent_id: int
    role: str
    status: AssignmentStatus
    assigned_at: datetime
    completed_at: datetime | None

    model_config = ConfigDict(
        from_attributes=True,
    )


class TaskResponse(BaseModel):
    """Schema for task data returned by the API."""

    id: int
    user_id: int
    title: str
    description: str
    status: TaskStatus
    created_at: datetime
    completed_at: datetime | None
    assignments: list[TaskAssignmentResponse]

    model_config = ConfigDict(
        from_attributes=True,
    )



class TaskAssignmentCreate(BaseModel):
    """Schema for creating an agent task assignment."""

    agent_id: int
    role: str = Field(min_length=1, max_length=100)
    required_capabilities: list[str] = Field(default_factory=list)
    required_permissions: list[str] = Field(default_factory=list)
    
    
    

class TaskAutomaticAssignmentCreate(BaseModel):
    """Schema for automatically selecting an agent for a task."""

    role: str = Field(min_length=1, max_length=100)
    required_capabilities: list[str] = Field(default_factory=list)
    required_permissions: list[str] = Field(default_factory=list)
