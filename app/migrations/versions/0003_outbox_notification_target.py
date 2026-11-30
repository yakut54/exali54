"""outbox notification target

Revision ID: 0003_outbox_notification_target
Revises: 0002_channel_publication_outbox
Create Date: 2026-11-30 00:00:00
"""

from alembic import op

revision = "0003_outbox_notification_target"
down_revision = "0002_channel_publication_outbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE channel_publication_outbox ADD COLUMN IF NOT EXISTS notify_mid VARCHAR(128)")
    op.execute("ALTER TABLE channel_publication_outbox ADD COLUMN IF NOT EXISTS notify_text TEXT")
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_channel_publication_outbox_notifications
        ON channel_publication_outbox(updated_at, id)
        WHERE notified_at IS NULL AND status IN ('sent', 'failed', 'uncertain')
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_channel_publication_outbox_notifications")
    op.execute("ALTER TABLE channel_publication_outbox DROP COLUMN IF EXISTS notify_text")
    op.execute("ALTER TABLE channel_publication_outbox DROP COLUMN IF EXISTS notify_mid")
