"""add deleted agent status

Revision ID: 031ef211c81a
Revises: 7c9ca4735134
Create Date: 2026-12-28 10:46:54.097865
"""

from typing import Sequence, Union

from alembic import op


revision: str = "031ef211c81a"
down_revision: Union[str, Sequence[str], None] = "7c9ca4735134"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TYPE agent_status ADD VALUE IF NOT EXISTS 'deleted'")


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM agents
                WHERE status::text = 'deleted'
            ) THEN
                RAISE EXCEPTION
                    'Cannot downgrade: agents still have deleted status';
            END IF;
        END
        $$;
    """)

    op.execute("""
        CREATE TYPE agent_status_old AS ENUM (
            'active',
            'inactive',
            'suspended'
        )
    """)

    op.execute("""
        ALTER TABLE agents
        ALTER COLUMN status TYPE agent_status_old
        USING status::text::agent_status_old
    """)

    op.execute("DROP TYPE agent_status")
    op.execute("ALTER TYPE agent_status_old RENAME TO agent_status")