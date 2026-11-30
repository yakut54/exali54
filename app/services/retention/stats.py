from db import get_db_pool
from services.retention.policy import RetentionPolicy


async def retention_stats(policy: RetentionPolicy) -> dict:
    async with get_db_pool().acquire() as conn:
        table_names = (
            "users",
            "user_states",
            "inbox_updates",
            "inbox_dedup_keys",
            "channel_requests",
            "channel_request_attachments",
            "channel_posts",
            "channel_publication_outbox",
            "rate_limits",
            "route_cache",
            "channel_admins",
        )
        placeholders = ",".join(f"'{name}'" for name in table_names)
        sizes = await conn.fetch(
            f"SELECT c.relname AS name, pg_total_relation_size(c.oid) AS bytes "
            f"FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            f"WHERE n.nspname = 'public' AND c.relname IN ({placeholders})"
        )
        tables = {}
        for row in sizes:
            rows = int(await conn.fetchval(f"SELECT COUNT(*) FROM {row['name']}"))
            tables[row["name"]] = {"rows": rows, "bytes": row["bytes"]}

        inbox = await conn.fetchrow(
            """
            SELECT COUNT(*) FILTER (WHERE status IN ('pending','processing')) AS active,
                   COUNT(*) FILTER (WHERE status = 'done') AS done,
                   COUNT(*) FILTER (WHERE status = 'failed') AS failed,
                   MIN(received_at) FILTER (WHERE status IN ('pending','processing')) AS oldest_active,
                   MIN(finished_at) FILTER (WHERE status IN ('done','failed')) AS oldest_terminal
            FROM inbox_updates
            """
        )
        outbox = await conn.fetchrow(
            """
            SELECT COUNT(*) FILTER (WHERE status IN ('pending','sending','uncertain')) AS active,
                   COUNT(*) FILTER (WHERE status = 'uncertain') AS uncertain,
                   COUNT(*) FILTER (WHERE status = 'sent') AS sent,
                   COUNT(*) FILTER (WHERE status = 'failed') AS failed,
                   COUNT(*) FILTER (WHERE notified_at IS NULL AND status IN ('sent','failed','uncertain')) AS unnotified,
                   MIN(created_at) FILTER (WHERE status = 'uncertain') AS oldest_uncertain,
                   MIN(locked_at) FILTER (WHERE status = 'sending') AS oldest_sending
            FROM channel_publication_outbox
            """
        )
        missing_audit = await conn.fetchval(
            """
            SELECT COUNT(*) FROM channel_publication_outbox o
            WHERE o.status = 'sent' AND NOT EXISTS (
                SELECT 1 FROM channel_posts p WHERE p.id = o.channel_post_id
                OR (p.channel_chat_id = o.channel_chat_id AND p.channel_mid = o.channel_mid)
            )
            """
        )
        requests = await conn.fetchrow(
            """
            SELECT COUNT(*) FILTER (WHERE status = 'publishing') AS publishing,
                   COUNT(*) FILTER (WHERE status IN ('draft','ready')) AS drafts,
                   COUNT(*) FILTER (WHERE status = 'published') AS published,
                   COUNT(*) FILTER (WHERE status = 'failed') AS failed,
                   MIN(updated_at) FILTER (WHERE status IN ('draft','ready','failed')) AS oldest_draft
            FROM channel_requests
            """
        )
        states = await conn.fetchrow(
            """
            SELECT COUNT(*) FILTER (WHERE state <> 'idle') AS active,
                   COUNT(*) FILTER (WHERE state = 'idle') AS idle,
                   MIN(updated_at) FILTER (WHERE state <> 'idle') AS oldest_active
            FROM user_states
            """
        )
        users = await conn.fetchrow(
            """
            SELECT COUNT(*) AS total,
                   COUNT(*) FILTER (WHERE last_seen_at <= NOW() - make_interval(days => $1)) AS inactive
            FROM users
            """,
            policy.user_delete_days,
        )
        caches = await conn.fetchrow(
            """
            SELECT (SELECT COUNT(*) FROM rate_limits WHERE reset_at <= NOW()) AS expired_rate_limits,
                   (SELECT COUNT(*) FROM route_cache) AS route_cache_rows,
                   (SELECT MIN(fetched_at) FROM route_cache) AS oldest_route_cache,
                   (SELECT COUNT(*) FROM channel_admins WHERE expires_at <= NOW()) AS expired_admins,
                   (SELECT COUNT(*) FROM inbox_dedup_keys) AS dedup_rows,
                   (SELECT MIN(received_at) FROM inbox_dedup_keys) AS oldest_dedup,
                   (SELECT COUNT(*) FROM channel_posts) AS post_rows,
                   (SELECT MIN(created_at) FROM channel_posts) AS oldest_post
            """
        )
        unknown_active = await conn.fetchval(
            "SELECT COUNT(*) FROM inbox_updates WHERE user_id IS NULL AND status IN ('pending','processing')"
        )
        operations = await conn.fetch(
            "SELECT operation, status, COUNT(*) AS count FROM channel_publication_outbox GROUP BY operation, status"
        )
        return {
            "tables": tables,
            "inbox": dict(inbox),
            "outbox": dict(outbox),
            "outbox_sent_missing_audit": missing_audit,
            "requests": dict(requests),
            "states": dict(states),
            "users": dict(users),
            "caches": dict(caches),
            "unknown_active_inbox_user": unknown_active,
            "publication_operations": [dict(row) for row in operations],
        }
