"""retention support

Revision ID: 0005_retention_support
Revises: 0004_security_limits
Create Date: 2026-11-30 00:00:00
"""

from alembic import op

revision = "0005_retention_support"
down_revision = "0004_security_limits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ")
    op.execute(
        """
        UPDATE users u SET last_seen_at = GREATEST(
            u.created_at,
            COALESCE((SELECT MAX(r.updated_at) FROM channel_requests r WHERE r.user_id = u.user_id), u.created_at),
            COALESCE((SELECT MAX(p.created_at) FROM channel_posts p WHERE p.admin_user_id = u.user_id), u.created_at),
            COALESCE((SELECT MAX(o.updated_at) FROM channel_publication_outbox o WHERE o.admin_user_id = u.user_id), u.created_at),
            COALESCE((SELECT MAX(o.updated_at) FROM channel_publication_outbox o WHERE o.notify_user_id = u.user_id), u.created_at)
        )
        """
    )
    op.execute("ALTER TABLE users ALTER COLUMN last_seen_at SET DEFAULT NOW()")
    op.execute("ALTER TABLE users ALTER COLUMN last_seen_at SET NOT NULL")

    op.execute("ALTER TABLE user_states ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()")
    op.execute("ALTER TABLE inbox_updates ADD COLUMN IF NOT EXISTS finished_at TIMESTAMPTZ")
    op.execute("ALTER TABLE inbox_updates ADD COLUMN IF NOT EXISTS user_id BIGINT")
    op.execute(
        """
        UPDATE inbox_updates SET finished_at = COALESCE(processed_at, received_at)
        WHERE status IN ('done', 'failed') AND finished_at IS NULL
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS inbox_dedup_keys (
            update_key VARCHAR(128) PRIMARY KEY,
            received_at TIMESTAMPTZ NOT NULL
        )
        """
    )
    op.execute(
        """
        INSERT INTO inbox_dedup_keys (update_key, received_at)
        SELECT update_key, received_at FROM inbox_updates
        ON CONFLICT (update_key) DO NOTHING
        """
    )

    indexes = (
        "CREATE INDEX IF NOT EXISTS idx_users_last_seen ON users(last_seen_at, user_id)",
        "CREATE INDEX IF NOT EXISTS idx_user_states_state_updated ON user_states(state, updated_at, user_id)",
        "CREATE INDEX IF NOT EXISTS idx_inbox_updates_terminal ON inbox_updates(status, finished_at, id) WHERE status IN ('done', 'failed')",
        "CREATE INDEX IF NOT EXISTS idx_inbox_updates_active_user ON inbox_updates(user_id, id) WHERE status IN ('pending', 'processing')",
        "CREATE INDEX IF NOT EXISTS idx_inbox_dedup_keys_received ON inbox_dedup_keys(received_at, update_key)",
        "CREATE INDEX IF NOT EXISTS idx_rate_limits_reset ON rate_limits(reset_at, rate_key)",
        "CREATE INDEX IF NOT EXISTS idx_route_cache_fetched ON route_cache(fetched_at, route_key)",
        "CREATE INDEX IF NOT EXISTS idx_channel_requests_status_updated ON channel_requests(status, updated_at, id)",
        "CREATE INDEX IF NOT EXISTS idx_channel_publication_outbox_sent ON channel_publication_outbox(sent_at, id) WHERE status = 'sent'",
        "CREATE INDEX IF NOT EXISTS idx_channel_publication_outbox_failed ON channel_publication_outbox(updated_at, id) WHERE status = 'failed'",
        "CREATE INDEX IF NOT EXISTS idx_channel_posts_created ON channel_posts(created_at, id)",
        "CREATE INDEX IF NOT EXISTS idx_channel_admins_expires_only ON channel_admins(expires_at, user_id)",
    )
    for statement in indexes:
        op.execute(statement)


def downgrade() -> None:
    for name in (
        "idx_channel_admins_expires_only",
        "idx_channel_posts_created",
        "idx_channel_publication_outbox_failed",
        "idx_channel_publication_outbox_sent",
        "idx_channel_requests_status_updated",
        "idx_route_cache_fetched",
        "idx_rate_limits_reset",
        "idx_inbox_dedup_keys_received",
        "idx_inbox_updates_active_user",
        "idx_inbox_updates_terminal",
        "idx_user_states_state_updated",
        "idx_users_last_seen",
    ):
        op.execute(f"DROP INDEX IF EXISTS {name}")
    op.execute("DROP TABLE IF EXISTS inbox_dedup_keys")
    op.execute("ALTER TABLE inbox_updates DROP COLUMN IF EXISTS user_id")
    op.execute("ALTER TABLE inbox_updates DROP COLUMN IF EXISTS finished_at")
    op.execute("ALTER TABLE user_states DROP COLUMN IF EXISTS updated_at")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS last_seen_at")
