
import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Integer,
    String,
    DateTime,
    Enum as SQLAlchemyEnum,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.agent import Agent
    from app.models.task import Task
    from app.models.reputation_review import ReputationReview


class UserRole(enum.Enum):
    ADMIN = "admin"
    AGENT_OWNER = "agent_owner"
    USER = "user"



class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    username: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        nullable=False,
    )

    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
        index=True,
    )

    hashed_password: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    role: Mapped[UserRole] = mapped_column(
        SQLAlchemyEnum(
            UserRole,
            name="user_role",
            values_callable=lambda enum_cls: [
                member.value for member in enum_cls
            ],
        ),
        default=UserRole.USER,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    agents: Mapped[list["Agent"]] = relationship(
        "Agent",
        back_populates="owner",
    )

    tasks: Mapped[list["Task"]] = relationship(
        "Task",
        back_populates="user",
    )

    submitted_reviews: Mapped[list["ReputationReview"]] = relationship(
        "ReputationReview",
        back_populates="reviewer",
        foreign_keys="ReputationReview.reviewer_id",
    )

    moderated_reviews: Mapped[list["ReputationReview"]] = relationship(
        "ReputationReview",
        back_populates="moderator",
        foreign_keys="ReputationReview.removed_by",
    )
