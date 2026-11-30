"""channel-first baseline

Revision ID: 0001_channel_first
Revises:
Create Date: 2026-11-30 00:00:00
"""

from alembic import op

revision = "0001_channel_first"
down_revision = None
branch_labels = None
depends_on = None

_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS users (
        user_id BIGINT PRIMARY KEY,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS channel_requests (
        id SERIAL PRIMARY KEY,
        user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
        type VARCHAR(16) NOT NULL CHECK (type IN ('cargo', 'transport')),
        raw_text TEXT NOT NULL,
        parsed_data JSONB NOT NULL DEFAULT '{}'::jsonb,
        formatted_text TEXT,
        distance_km INT,
        is_distance_approx BOOLEAN NOT NULL DEFAULT FALSE,
        rate_per_km NUMERIC(12, 2),
        status VARCHAR(24) NOT NULL DEFAULT 'draft'
            CHECK (status IN ('draft', 'ready', 'publishing', 'published', 'failed')),
        channel_chat_id BIGINT,
        channel_mid VARCHAR(128),
        url TEXT,
        published_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_channel_requests_user_created ON channel_requests(user_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_channel_requests_status ON channel_requests(status, created_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS channel_posts (
        id SERIAL PRIMARY KEY,
        kind VARCHAR(16) NOT NULL CHECK (kind IN ('admin', 'cargo', 'transport')),
        request_id INT REFERENCES channel_requests(id) ON DELETE SET NULL,
        admin_user_id BIGINT,
        channel_chat_id BIGINT NOT NULL,
        channel_mid VARCHAR(128) NOT NULL,
        url TEXT,
        text TEXT NOT NULL,
        attachments JSONB NOT NULL DEFAULT '[]'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (channel_chat_id, channel_mid)
    )
    """,
    "ALTER TABLE channel_requests ADD COLUMN IF NOT EXISTS url TEXT",
    "ALTER TABLE channel_posts ADD COLUMN IF NOT EXISTS url TEXT",
    "CREATE INDEX IF NOT EXISTS idx_channel_posts_kind_created ON channel_posts(kind, created_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS channel_admins (
        channel_chat_id BIGINT NOT NULL,
        user_id BIGINT NOT NULL,
        is_admin BOOLEAN NOT NULL DEFAULT TRUE,
        permissions JSONB NOT NULL DEFAULT '[]'::jsonb,
        checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        expires_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (channel_chat_id, user_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_channel_admins_expires ON channel_admins(channel_chat_id, expires_at)",
    """
    CREATE TABLE IF NOT EXISTS channel_admin_sync (
        channel_chat_id BIGINT PRIMARY KEY,
        last_success_at TIMESTAMPTZ,
        last_error_at TIMESTAMPTZ,
        last_error TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS user_states (
        user_id BIGINT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
        state VARCHAR(64) NOT NULL DEFAULT 'idle',
        channel_request_id INT REFERENCES channel_requests(id) ON DELETE SET NULL,
        revision INT NOT NULL DEFAULT 0,
        context JSONB NOT NULL DEFAULT '{}'::jsonb,
        last_mid VARCHAR(128),
        last_text TEXT
    )
    """,
    "ALTER TABLE user_states ADD COLUMN IF NOT EXISTS last_mid VARCHAR(128)",
    "ALTER TABLE user_states ADD COLUMN IF NOT EXISTS last_text TEXT",
    "ALTER TABLE user_states ADD COLUMN IF NOT EXISTS channel_request_id INT REFERENCES channel_requests(id) ON DELETE SET NULL",
    "ALTER TABLE user_states ADD COLUMN IF NOT EXISTS revision INT NOT NULL DEFAULT 0",
    "ALTER TABLE user_states ADD COLUMN IF NOT EXISTS context JSONB NOT NULL DEFAULT '{}'::jsonb",
    """
    CREATE TABLE IF NOT EXISTS inbox_updates (
        id BIGSERIAL PRIMARY KEY,
        update_key VARCHAR(128) UNIQUE NOT NULL,
        payload JSONB NOT NULL,
        status VARCHAR(16) NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending', 'processing', 'done', 'failed')),
        attempts INT NOT NULL DEFAULT 0,
        available_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        started_at TIMESTAMPTZ,
        processed_at TIMESTAMPTZ,
        last_error TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_inbox_updates_pending ON inbox_updates(status, available_at, id)",
    """
    CREATE TABLE IF NOT EXISTS route_cache (
        route_key VARCHAR(256) PRIMARY KEY,
        distance_km INT NOT NULL,
        is_approx BOOLEAN NOT NULL DEFAULT FALSE,
        fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
)


def upgrade() -> None:
    for statement in _STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Downgrade of the channel-first baseline is not supported")
