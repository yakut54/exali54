"""request media and management

Revision ID: 0007_request_media_management
Revises: 0006_observability
Create Date: 2026-11-30 00:00:00
"""

from alembic import op

revision = "0007_request_media_management"
down_revision = "0006_observability"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE channel_requests ADD COLUMN IF NOT EXISTS creation_key VARCHAR(200)"
    )
    op.execute("ALTER TABLE channel_requests ADD COLUMN IF NOT EXISTS version INT NOT NULL DEFAULT 1")
    op.execute("ALTER TABLE channel_requests ADD COLUMN IF NOT EXISTS pending_edit JSONB")
    op.execute(
        "ALTER TABLE channel_requests ADD COLUMN IF NOT EXISTS pending_edit_revision INT NOT NULL DEFAULT 0"
    )
    op.execute("ALTER TABLE channel_requests ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ")
    op.execute(
        "ALTER TABLE channel_requests ADD COLUMN IF NOT EXISTS attachments JSONB NOT NULL DEFAULT '[]'::jsonb"
    )
    op.execute("ALTER TABLE channel_requests DROP CONSTRAINT IF EXISTS channel_requests_status_check")
    op.execute(
        """
        ALTER TABLE channel_requests ADD CONSTRAINT channel_requests_status_check
        CHECK (status IN ('draft', 'ready', 'publishing', 'published', 'failed', 'deleted'))
        """
    )
    op.execute("ALTER TABLE channel_requests DROP CONSTRAINT IF EXISTS channel_requests_type_check")
    op.execute("ALTER TABLE channel_requests ALTER COLUMN type DROP NOT NULL")
    op.execute(
        """
        ALTER TABLE channel_requests ADD CONSTRAINT channel_requests_type_check
        CHECK (type IN ('cargo', 'transport') OR (status IN ('draft', 'deleted') AND type IS NULL))
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_channel_requests_creation "
        "ON channel_requests(user_id, creation_key) WHERE creation_key IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_channel_requests_user_updated "
        "ON channel_requests(user_id, updated_at DESC, id DESC)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS channel_request_attachments (
            id BIGSERIAL PRIMARY KEY,
            request_id INT NOT NULL REFERENCES channel_requests(id) ON DELETE CASCADE,
            source_key VARCHAR(200) NOT NULL,
            sha256 CHAR(64) NOT NULL,
            mime_type VARCHAR(32) NOT NULL,
            size_bytes INT NOT NULL CHECK (size_bytes > 0),
            data BYTEA,
            max_payload JSONB,
            status VARCHAR(16) NOT NULL DEFAULT 'stored'
                CHECK (status IN ('stored', 'uploaded', 'deleted', 'scrubbed')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (request_id, source_key)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_channel_request_attachments_request "
        "ON channel_request_attachments(request_id, status, id)"
    )

    op.execute("ALTER TABLE channel_posts ADD COLUMN IF NOT EXISTS request_version INT NOT NULL DEFAULT 1")
    op.execute("ALTER TABLE channel_posts ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ")
    op.execute(
        "ALTER TABLE channel_posts ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()"
    )

    op.execute(
        "ALTER TABLE channel_publication_outbox ADD COLUMN IF NOT EXISTS operation VARCHAR(16) NOT NULL DEFAULT 'publish'"
    )
    op.execute("ALTER TABLE channel_publication_outbox ADD COLUMN IF NOT EXISTS request_version INT")
    op.execute("ALTER TABLE channel_publication_outbox ADD COLUMN IF NOT EXISTS target_mid VARCHAR(128)")
    op.execute("UPDATE channel_publication_outbox SET request_version = 1 WHERE request_version IS NULL")
    op.execute("ALTER TABLE channel_publication_outbox ALTER COLUMN request_version SET NOT NULL")
    op.execute(
        "ALTER TABLE channel_publication_outbox DROP CONSTRAINT IF EXISTS ck_publication_outbox_operation"
    )
    op.execute(
        """
        ALTER TABLE channel_publication_outbox ADD CONSTRAINT ck_publication_outbox_operation
        CHECK (operation IN ('publish', 'edit', 'delete'))
        """
    )
    op.execute(
        "ALTER TABLE channel_publication_outbox DROP CONSTRAINT IF EXISTS ck_publication_outbox_version"
    )
    op.execute(
        """
        ALTER TABLE channel_publication_outbox ADD CONSTRAINT ck_publication_outbox_version
        CHECK (request_version > 0)
        """
    )
    op.execute(
        "ALTER TABLE channel_publication_outbox DROP CONSTRAINT IF EXISTS ck_publication_outbox_source"
    )
    op.execute(
        """
        ALTER TABLE channel_publication_outbox ADD CONSTRAINT ck_publication_outbox_source
        CHECK (
            (kind = 'admin' AND operation = 'publish' AND request_id IS NULL AND admin_user_id IS NOT NULL)
            OR (kind IN ('cargo', 'transport') AND request_id IS NOT NULL AND admin_user_id IS NULL)
        )
        """
    )
    op.execute(
        "ALTER TABLE channel_publication_outbox DROP CONSTRAINT IF EXISTS "
        "channel_publication_outbox_channel_chat_id_channel_mid_key"
    )
    op.execute("DROP INDEX IF EXISTS uq_channel_publication_outbox_request")
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_channel_publication_outbox_publish
        ON channel_publication_outbox(request_id)
        WHERE operation = 'publish' AND status IN ('pending', 'sending', 'sent', 'uncertain')
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_channel_publication_outbox_mutation
        ON channel_publication_outbox(request_id)
        WHERE operation IN ('edit', 'delete') AND status IN ('pending', 'sending', 'uncertain')
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_channel_publication_outbox_pending_operation "
        "ON channel_publication_outbox(operation, status, available_at, id)"
    )


def downgrade() -> None:
    raise RuntimeError("Downgrade after request media/management is not supported")
