"""add agent identity, outcomes, and security events

Revision ID: e8f4c2b9a761
Revises: d2e7a9c1f604
Create Date: 2026-12-28 17:45:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e8f4c2b9a761"
down_revision: Union[str, Sequence[str], None] = "d2e7a9c1f604"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "agents",
        sa.Column("identity_public_key", sa.Text(), nullable=True),
    )
    op.add_column(
        "agents",
        sa.Column("identity_fingerprint", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "agents",
        sa.Column(
            "identity_verified_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "agents",
        sa.Column("identity_challenge_hash", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "agents",
        sa.Column(
            "identity_challenge_expires_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.create_unique_constraint(
        "uq_agents_identity_fingerprint",
        "agents",
        ["identity_fingerprint"],
    )
    op.create_index(
        "ix_agents_owner_status",
        "agents",
        ["owner_id", "status"],
    )

    op.add_column(
        "agent_reputation",
        sa.Column(
            "trust_score",
            sa.Numeric(5, 2),
            server_default="0.00",
            nullable=False,
        ),
    )
    op.add_column(
        "agent_reputation",
        sa.Column(
            "successful_tasks",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "agent_reputation",
        sa.Column(
            "failed_tasks",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_agent_reputation_trust_score_range",
        "agent_reputation",
        "trust_score >= 0 AND trust_score <= 100",
    )
    op.create_check_constraint(
        "ck_agent_reputation_successful_tasks_nonnegative",
        "agent_reputation",
        "successful_tasks >= 0",
    )
    op.create_check_constraint(
        "ck_agent_reputation_failed_tasks_nonnegative",
        "agent_reputation",
        "failed_tasks >= 0",
    )

    op.create_table(
        "agent_outcomes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("agent_id", sa.Integer(), nullable=False),
        sa.Column("execution_id", sa.Integer(), nullable=False),
        sa.Column("task_assignment_id", sa.Integer(), nullable=False),
        sa.Column("succeeded", sa.Boolean(), nullable=False),
        sa.Column("evidence_digest", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["execution_runs.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["task_assignment_id"],
            ["task_assignments.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "execution_id",
            "task_assignment_id",
            name="uq_agent_outcome_execution_assignment",
        ),
    )
    op.create_index(
        "ix_agent_outcomes_agent_created",
        "agent_outcomes",
        ["agent_id", "created_at"],
    )

    op.create_table(
        "security_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("agent_id", sa.Integer(), nullable=True),
        sa.Column("event_type", sa.String(length=100), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column(
            "details",
            sa.JSON(),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_security_events_created",
        "security_events",
        ["created_at"],
    )
    op.create_index(
        "ix_security_events_agent_created",
        "security_events",
        ["agent_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_security_events_agent_created",
        table_name="security_events",
    )
    op.drop_index(
        "ix_security_events_created",
        table_name="security_events",
    )
    op.drop_table("security_events")
    op.drop_index(
        "ix_agent_outcomes_agent_created",
        table_name="agent_outcomes",
    )
    op.drop_table("agent_outcomes")
    op.drop_constraint(
        "ck_agent_reputation_failed_tasks_nonnegative",
        "agent_reputation",
        type_="check",
    )
    op.drop_constraint(
        "ck_agent_reputation_successful_tasks_nonnegative",
        "agent_reputation",
        type_="check",
    )
    op.drop_column("agent_reputation", "failed_tasks")
    op.drop_column("agent_reputation", "successful_tasks")
    op.drop_constraint(
        "ck_agent_reputation_trust_score_range",
        "agent_reputation",
        type_="check",
    )
    op.drop_column("agent_reputation", "trust_score")
    op.drop_constraint(
        "uq_agents_identity_fingerprint",
        "agents",
        type_="unique",
    )
    op.drop_index("ix_agents_owner_status", table_name="agents")
    op.drop_column("agents", "identity_challenge_expires_at")
    op.drop_column("agents", "identity_challenge_hash")
    op.drop_column("agents", "identity_verified_at")
    op.drop_column("agents", "identity_fingerprint")
    op.drop_column("agents", "identity_public_key")
