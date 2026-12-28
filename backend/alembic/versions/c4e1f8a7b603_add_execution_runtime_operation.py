"""add runtime operation metadata to execution steps

Revision ID: c4e1f8a7b603
Revises: b9d2f6a4c013
Create Date: 2026-12-28 16:32:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4e1f8a7b603"
down_revision: Union[str, Sequence[str], None] = "b9d2f6a4c013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "execution_steps",
        sa.Column("runtime_operation", sa.String(length=50), nullable=True),
    )
    op.add_column(
        "execution_steps",
        sa.Column(
            "runtime_parameters",
            sa.JSON(),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )
    op.alter_column(
        "execution_steps",
        "runtime_parameters",
        server_default=None,
    )


def downgrade() -> None:
    op.drop_column("execution_steps", "runtime_parameters")
    op.drop_column("execution_steps", "runtime_operation")
