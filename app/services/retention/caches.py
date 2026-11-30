from services.retention.actions_common import delete_action
from services.retention.models import CleanupAction
from services.retention.policy import RetentionPolicy


def _expired_admins(policy: RetentionPolicy) -> CleanupAction:
    where = "expires_at <= NOW() - make_interval(days => $1)"
    return CleanupAction(
        "channel_admins.delete",
        "caches",
        f"SELECT COUNT(*) FROM channel_admins t WHERE {where}",
        f"""
        WITH candidates AS (
            SELECT channel_chat_id, user_id FROM channel_admins t WHERE {where}
            ORDER BY channel_chat_id, user_id FOR UPDATE SKIP LOCKED LIMIT $2
        ), deleted AS (
            DELETE FROM channel_admins t USING candidates c
            WHERE t.channel_chat_id = c.channel_chat_id AND t.user_id = c.user_id
              AND ({where}) RETURNING t.user_id
        ) SELECT COUNT(*) FROM deleted
        """,
        (policy.channel_admin_delete_days,),
    )


def actions(policy: RetentionPolicy) -> list[CleanupAction]:
    return [
        delete_action("rate_limits.delete", "caches", "rate_limits", "reset_at <= NOW()", key_column="rate_key"),
        delete_action(
            "route_cache.delete",
            "caches",
            "route_cache",
            "fetched_at <= NOW() - make_interval(days => $1)",
            (policy.route_cache_delete_days,),
            key_column="route_key",
        ),
        _expired_admins(policy),
    ]
