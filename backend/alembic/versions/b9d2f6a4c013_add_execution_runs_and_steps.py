"""add execution runs and steps

Revision ID: b9d2f6a4c013
Revises: 031ef211c81a
Create Date: 2026-12-28 16:15:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b9d2f6a4c013"
down_revision: Union[str, Sequence[str], None] = "031ef211c81a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


execution_status = postgresql.ENUM(
    "pending",
    "running",
    "completed",
    "failed",
    "cancelled",
    name="execution_status",
    create_type=False,
)
execution_step_status = postgresql.ENUM(
    "pending",
    "running",
    "completed",
    "failed",
    "cancelled",
    name="execution_step_status",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    execution_status.create(bind, checkfirst=True)
    execution_step_status.create(bind, checkfirst=True)

    op.create_table(
        "execution_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("task_id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            execution_status,
            server_default="pending",
            nullable=False,
        ),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("expected_outcome", sa.Text(), nullable=True),
        sa.Column("plan_snapshot", sa.JSON(), nullable=False),
        sa.Column("input_context", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_execution_runs_owner_created",
        "execution_runs",
        ["owner_id", "created_at"],
    )
    op.create_index(
        "ix_execution_runs_owner_id",
        "execution_runs",
        ["owner_id"],
    )
    op.create_index(
        "ix_execution_runs_status",
        "execution_runs",
        ["status"],
    )
    op.create_index(
        "ix_execution_runs_task_id",
        "execution_runs",
        ["task_id"],
    )

    op.create_table(
        "execution_steps",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("execution_id", sa.Integer(), nullable=False),
        sa.Column("task_assignment_id", sa.Integer(), nullable=False),
        sa.Column("agent_id", sa.Integer(), nullable=False),
        sa.Column("step_number", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("dependencies", sa.JSON(), nullable=False),
        sa.Column("required_capabilities", sa.JSON(), nullable=False),
        sa.Column("required_permissions", sa.JSON(), nullable=False),
        sa.Column(
            "status",
            execution_step_status,
            server_default="pending",
            nullable=False,
        ),
        sa.Column("input_context", sa.JSON(), nullable=False),
        sa.Column("output", sa.JSON(), nullable=True),
        sa.Column("error_details", sa.Text(), nullable=True),
        sa.Column(
            "attempt_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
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
            "step_number",
            name="uq_execution_step_number",
        ),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index(
        "ix_execution_steps_assignment_id",
        "execution_steps",
        ["task_assignment_id"],
    )
    op.create_index(
        "ix_execution_steps_execution_status",
        "execution_steps",
        ["execution_id", "status"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_execution_steps_execution_status",
        table_name="execution_steps",
    )
    op.drop_index(
        "ix_execution_steps_assignment_id",
        table_name="execution_steps",
    )
    op.drop_table("execution_steps")
    op.drop_index("ix_execution_runs_task_id", table_name="execution_runs")
    op.drop_index("ix_execution_runs_status", table_name="execution_runs")
    op.drop_index("ix_execution_runs_owner_id", table_name="execution_runs")
    op.drop_index(
        "ix_execution_runs_owner_created",
        table_name="execution_runs",
    )
    op.drop_table("execution_runs")

    bind = op.get_bind()
    execution_step_status.drop(bind, checkfirst=True)
    execution_status.drop(bind, checkfirst=True)
