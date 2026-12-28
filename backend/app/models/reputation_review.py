
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.agent import Agent
    from app.models.user import User
    from app.models.task import Task


class ReputationReview(Base):
    """Stores verified reputation reviews for agents."""

    __tablename__ = "reputation_reviews"

    __table_args__ = (
        UniqueConstraint(
            "agent_id",
            "task_id",
            name="uq_reputation_review_agent_task",
        ),
        CheckConstraint(
            "rating >= 1 AND rating <= 5",
            name="ck_reputation_review_rating_range",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    agent_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("agents.id"),
        nullable=False,
        index=True,
    )

    task_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("tasks.id"),
        nullable=False,
        index=True,
    )

    reviewer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    rating: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    comment: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    is_removed: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
        nullable=False,
    )

    removed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    removed_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        nullable=True,
    )

    removal_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    agent: Mapped["Agent"] = relationship(
        "Agent",
        back_populates="reviews",
    )

    reviewer: Mapped["User"] = relationship(
        "User",
        back_populates="submitted_reviews",
        foreign_keys=[reviewer_id],
    )

    moderator: Mapped["User | None"] = relationship(
        "User",
        back_populates="moderated_reviews",
        foreign_keys=[removed_by],
    )

    task: Mapped["Task"] = relationship(
        "Task",
        back_populates="reviews",
    )
