"""channel publication outbox

Revision ID: 0002_channel_publication_outbox
Revises: 0001_channel_first
Create Date: 2026-11-30 00:00:00
"""

from alembic import op

revision = "0002_channel_publication_outbox"
down_revision = "0001_channel_first"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS channel_publication_outbox (
            id BIGSERIAL PRIMARY KEY,
            idempotency_key VARCHAR(200) NOT NULL UNIQUE,
            kind VARCHAR(16) NOT NULL CHECK (kind IN ('admin', 'cargo', 'transport')),
            request_id INT REFERENCES channel_requests(id) ON DELETE RESTRICT,
            admin_user_id BIGINT,
            notify_user_id BIGINT,
            channel_chat_id BIGINT NOT NULL,
            payload JSONB NOT NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'sending', 'sent', 'uncertain', 'failed')),
            attempts INT NOT NULL DEFAULT 0 CHECK (attempts >= 0),
            available_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            locked_at TIMESTAMPTZ,
            locked_by VARCHAR(64),
            last_error TEXT,
            channel_mid VARCHAR(128),
            url TEXT,
            channel_post_id INT REFERENCES channel_posts(id) ON DELETE SET NULL,
            notified_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            sent_at TIMESTAMPTZ,
            CONSTRAINT ck_publication_outbox_source CHECK (
                (kind = 'admin' AND request_id IS NULL AND admin_user_id IS NOT NULL)
                OR (kind IN ('cargo', 'transport') AND request_id IS NOT NULL AND admin_user_id IS NULL)
            ),
            CONSTRAINT ck_publication_outbox_payload CHECK (jsonb_typeof(payload) = 'object'),
            CONSTRAINT ck_publication_outbox_sent CHECK (
                status <> 'sent' OR (channel_mid IS NOT NULL AND sent_at IS NOT NULL)
            ),
            UNIQUE (channel_chat_id, channel_mid)
        )
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_channel_publication_outbox_request
        ON channel_publication_outbox(request_id) WHERE request_id IS NOT NULL
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_channel_publication_outbox_pending
        ON channel_publication_outbox(status, available_at, id)
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_channel_publication_outbox_sending
        ON channel_publication_outbox(locked_at) WHERE status = 'sending'
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS channel_publication_outbox")
