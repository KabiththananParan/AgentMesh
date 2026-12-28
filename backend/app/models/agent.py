
import base64
import binascii
import enum
import hashlib
import hmac
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Integer,
    String,
    Text,
    Index,
    UniqueConstraint,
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
    from app.models.agent_outcome import AgentOutcome


class AgentStatus(str, enum.Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    SUSPENDED = "suspended"
    DELETED = "deleted"


class Agent(Base):
    __tablename__ = "agents"
    __table_args__ = (
        UniqueConstraint(
            "identity_fingerprint",
            name="uq_agents_identity_fingerprint",
        ),
        Index("ix_agents_owner_status", "owner_id", "status"),
    )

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

    identity_public_key: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    identity_fingerprint: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )

    identity_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    identity_challenge_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )

    identity_challenge_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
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

    outcomes: Mapped[list["AgentOutcome"]] = relationship(
        "AgentOutcome",
        back_populates="agent",
        cascade="all, delete-orphan",
    )

    @property
    def identity_verified(self) -> bool:
        if (
            self.identity_public_key is None
            or self.identity_fingerprint is None
            or self.identity_verified_at is None
        ):
            return False
        try:
            public_key = base64.b64decode(
                self.identity_public_key,
                validate=True,
            )
        except (binascii.Error, ValueError):
            return False
        return (
            len(public_key) == 32
            and hmac.compare_digest(
                hashlib.sha256(public_key).hexdigest(),
                self.identity_fingerprint,
            )
        )

    @property
    def trust_score(self) -> Decimal:
        if self.reputation is None:
            return Decimal("0.00")
        return self.reputation.trust_score

    @property
    def successful_tasks(self) -> int:
        return self.reputation.successful_tasks if self.reputation else 0

    @property
    def failed_tasks(self) -> int:
        return self.reputation.failed_tasks if self.reputation else 0
