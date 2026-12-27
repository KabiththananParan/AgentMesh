
from typing import TYPE_CHECKING

from sqlalchemy import (
    Integer,
    String,
    ForeignKey,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.agent import Agent


class AgentCapability(Base):
    __tablename__ = "agent_capabilities"

    __table_args__ = (
        UniqueConstraint(
            "agent_id",
            "capability",
            name="uq_agent_capability",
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

    capability: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    agent: Mapped["Agent"] = relationship(
        "Agent",
        back_populates="capabilities",
    )
