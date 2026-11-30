"""observability audit

Revision ID: 0006_observability
Revises: 0005_retention_support
Create Date: 2026-11-30 00:00:00
"""

from alembic import op

revision = "0006_observability"
down_revision = "0005_retention_support"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS retention_runs (
            id BIGSERIAL PRIMARY KEY,
            started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            finished_at TIMESTAMPTZ,
            outcome VARCHAR(16) NOT NULL DEFAULT 'running'
                CHECK (outcome IN ('running', 'success', 'failure')),
            changed_rows JSONB NOT NULL DEFAULT '{}'::jsonb,
            error_code TEXT
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_retention_runs_outcome_finished "
        "ON retention_runs(outcome, finished_at DESC)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_retention_runs_outcome_finished")
    op.execute("DROP TABLE IF EXISTS retention_runs")
