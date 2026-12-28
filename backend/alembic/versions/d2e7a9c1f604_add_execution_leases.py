"""add execution worker leases and unknown outcomes

Revision ID: d2e7a9c1f604
Revises: c4e1f8a7b603
Create Date: 2027-01-08 12:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d2e7a9c1f604"
down_revision: Union[str, Sequence[str], None] = "c4e1f8a7b603"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "execution_runs",
        sa.Column("worker_id", sa.String(length=100), nullable=True),
    )
    op.add_column(
        "execution_runs",
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "execution_runs",
        sa.Column(
            "lease_expires_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "execution_steps",
        sa.Column(
            "lease_expires_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "execution_steps",
        sa.Column(
            "outcome_unknown",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_execution_runs_status_lease",
        "execution_runs",
        ["status", "lease_expires_at"],
    )
    op.create_index(
        "ix_execution_steps_execution_status_lease",
        "execution_steps",
        ["execution_id", "status", "lease_expires_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_execution_steps_execution_status_lease",
        table_name="execution_steps",
    )
    op.drop_index(
        "ix_execution_runs_status_lease",
        table_name="execution_runs",
    )
    op.drop_column("execution_steps", "outcome_unknown")
    op.drop_column("execution_steps", "lease_expires_at")
    op.drop_column("execution_runs", "lease_expires_at")
    op.drop_column("execution_runs", "heartbeat_at")
    op.drop_column("execution_runs", "worker_id")
