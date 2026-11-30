"""security limits

Revision ID: 0004_security_limits
Revises: 0003_outbox_notification_target
Create Date: 2026-11-30 00:00:00
"""

from alembic import op

revision = "0004_security_limits"
down_revision = "0003_outbox_notification_target"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS rate_limits (
            rate_key VARCHAR(200) PRIMARY KEY,
            request_count INT NOT NULL DEFAULT 0 CHECK (request_count >= 0),
            reset_at TIMESTAMPTZ NOT NULL
        )
        """
    )
    op.execute("ALTER TABLE channel_requests ALTER COLUMN rate_per_km TYPE NUMERIC(20, 2)")
    op.execute("UPDATE inbox_updates SET last_error = 'historical error cleared for redaction' WHERE last_error IS NOT NULL")
    op.execute(
        "UPDATE channel_publication_outbox SET last_error = 'historical error cleared for redaction' "
        "WHERE last_error IS NOT NULL"
    )
    op.execute(
        "UPDATE channel_admin_sync SET last_error = 'historical error cleared for redaction' "
        "WHERE last_error IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE channel_requests ALTER COLUMN rate_per_km TYPE NUMERIC(12, 2)")
    op.execute("DROP TABLE IF EXISTS rate_limits")
