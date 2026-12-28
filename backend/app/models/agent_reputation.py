
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.agent import Agent


class AgentReputation(Base):
    """Stores the calculated reputation summary for an agent."""

    __tablename__ = "agent_reputation"

    __table_args__ = (
        CheckConstraint(
            "score >= 0 AND score <= 100",
            name="ck_agent_reputation_score_range",
        ),
        CheckConstraint(
            "total_reviews >= 0",
            name="ck_agent_reputation_total_reviews_nonnegative",
        ),
    )

    agent_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("agents.id"),
        primary_key=True,
    )

    score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("0.00"),
        server_default="0.00",
        nullable=False,
    )

    total_reviews: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    agent: Mapped["Agent"] = relationship(
        "Agent",
        back_populates="reputation",
    )
