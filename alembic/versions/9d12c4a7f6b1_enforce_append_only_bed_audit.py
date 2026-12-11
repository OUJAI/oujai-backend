"""Enforce append-only behavior for bed state audit history.

Revision ID: 9d12c4a7f6b1
Revises: cc0b9e7f9fa6
Create Date: 2026-12-11
"""

from typing import Sequence, Union

from alembic import op


revision: str = "9d12c4a7f6b1"
down_revision: Union[str, None] = "cc0b9e7f9fa6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION oujai_reject_bed_audit_mutation()
            RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            BEGIN
                RAISE EXCEPTION 'bed_state_transitions is append-only';
            END;
            $$;
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_bed_state_transitions_append_only
            BEFORE UPDATE OR DELETE ON bed_state_transitions
            FOR EACH ROW
            EXECUTE FUNCTION oujai_reject_bed_audit_mutation();
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            "DROP TRIGGER IF EXISTS trg_bed_state_transitions_append_only "
            "ON bed_state_transitions"
        )
        op.execute("DROP FUNCTION IF EXISTS oujai_reject_bed_audit_mutation()")
