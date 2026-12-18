"""Job history: allow more than one entry for an employee on one date.

Phase 4 (DATABASE §5.3, DB-19; PRD FR-EMP-04, FR-EMP-05).

`employee_job_history` is append-only, so a mistake can only be put right by a
new `correction` entry. With UNIQUE (employee_id, effective_from), a change made
on the same date as the previous entry could not be corrected, and an onboarding
employee could not be changed before their joining date. The unique is replaced
by an index: for one date, the most recently recorded entry is the one in force.

Downgrading fails while any employee has two entries for one date; those rows
must be resolved by hand first, since history cannot be deleted by the app.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-18
"""

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE employee_job_history"
        " DROP CONSTRAINT uq_employee_job_history_employee_id_effective_from"
    )
    op.execute(
        "CREATE INDEX ix_employee_job_history_employee_id_effective_from"
        " ON employee_job_history (employee_id, effective_from, created_at)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX ix_employee_job_history_employee_id_effective_from")
    op.execute(
        "ALTER TABLE employee_job_history"
        " ADD CONSTRAINT uq_employee_job_history_employee_id_effective_from"
        " UNIQUE (employee_id, effective_from)"
    )
