
import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Integer,
    String,
    Text,
    DateTime,
    ForeignKey,
    Enum as SQLAlchemyEnum,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.agent_capability import AgentCapability
    from app.models.agent_permission import AgentPermission
    from app.models.task_assignment import TaskAssignment
    from app.models.agent_reputation import AgentReputation
    from app.models.reputation_review import ReputationReview


class AgentStatus(str, enum.Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    SUSPENDED = "suspended"
    DELETED = "deleted"


class Agent(Base):
    __tablename__ = "agents"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    owner_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    status: Mapped[AgentStatus] = mapped_column(
        SQLAlchemyEnum(
            AgentStatus,
            name="agent_status",
            values_callable=lambda enum_cls: [
                member.value for member in enum_cls
            ],
        ),
        default=AgentStatus.ACTIVE,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    owner: Mapped["User"] = relationship(
        "User",
        back_populates="agents",
    )

    capabilities: Mapped[list["AgentCapability"]] = relationship(
        "AgentCapability",
        back_populates="agent",
        cascade="all, delete-orphan",
    )

    permissions: Mapped[list["AgentPermission"]] = relationship(
        "AgentPermission",
        back_populates="agent",
        cascade="all, delete-orphan",
    )

    assignments: Mapped[list["TaskAssignment"]] = relationship(
        "TaskAssignment",
        back_populates="agent",
        cascade="all, delete-orphan",
    )

    # One-to-one reputation summary
    reputation: Mapped["AgentReputation | None"] = relationship(
        "AgentReputation",
        back_populates="agent",
        uselist=False,
        cascade="all, delete-orphan",
    )

    # One-to-many reputation reviews
    reviews: Mapped[list["ReputationReview"]] = relationship(
        "ReputationReview",
        back_populates="agent",
    )
