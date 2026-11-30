from config import settings
from db import get_db_pool
from services.retention.actions_common import delete_action, update_action
from services.retention.models import CleanupAction
from services.retention.policy import RetentionPolicy

_NO_ACTIVE_INBOX = (
    "NOT EXISTS (SELECT 1 FROM inbox_updates i "
    "WHERE i.user_id = t.user_id AND i.status IN ('pending', 'processing'))"
)


def actions(policy: RetentionPolicy) -> list[CleanupAction]:
    return [
        update_action(
            "states.idle.scrub",
            "states_users",
            "user_states",
            "last_text = NULL",
            f"state = 'idle' AND updated_at <= NOW() - make_interval(days => $1) "
            f"AND {_NO_ACTIVE_INBOX} AND last_text IS NOT NULL",
            (policy.idle_state_scrub_days,),
            key_column="user_id",
        ),
        delete_action(
            "states.idle.delete",
            "states_users",
            "user_states",
            f"state = 'idle' AND updated_at <= NOW() - make_interval(days => $1) AND {_NO_ACTIVE_INBOX}",
            (policy.idle_state_delete_days,),
            key_column="user_id",
        ),
        delete_action(
            "users.delete",
            "states_users",
            "users",
            "last_seen_at <= NOW() - make_interval(days => $1) AND t.user_id <> $2 "
            "AND NOT EXISTS (SELECT 1 FROM user_states s WHERE s.user_id = t.user_id) "
            "AND NOT EXISTS (SELECT 1 FROM channel_requests r WHERE r.user_id = t.user_id) "
            "AND NOT EXISTS (SELECT 1 FROM inbox_updates i WHERE i.user_id = t.user_id) "
            "AND NOT EXISTS (SELECT 1 FROM channel_publication_outbox o "
            "WHERE o.notify_user_id = t.user_id OR o.admin_user_id = t.user_id) "
            "AND NOT EXISTS (SELECT 1 FROM channel_posts p WHERE p.admin_user_id = t.user_id) "
            "AND NOT EXISTS (SELECT 1 FROM channel_admins a WHERE a.user_id = t.user_id)",
            (policy.user_delete_days, settings.ADMIN_USER_ID),
            key_column="user_id",
        ),
    ]


async def expire_fsm(user_id: int, expected_revision: int) -> bool:
    async with get_db_pool().acquire() as conn, conn.transaction():
        state = await conn.fetchrow(
            "SELECT revision FROM user_states WHERE user_id = $1 FOR UPDATE",
            user_id,
        )
        if state is None or state["revision"] != expected_revision:
            return False
        active = await conn.fetchval(
            "SELECT EXISTS (SELECT 1 FROM inbox_updates WHERE user_id = $1 "
            "AND status IN ('pending', 'processing'))",
            user_id,
        )
        if active:
            return False
        changed = await conn.fetchval(
            """
            UPDATE user_states
            SET state = 'idle', channel_request_id = NULL, context = '{}'::jsonb,
                last_mid = NULL, last_text = NULL, revision = revision + 1, updated_at = NOW()
            WHERE user_id = $1 AND state <> 'idle' AND revision = $2
            RETURNING user_id
            """,
            user_id,
            expected_revision,
        )
    return changed is not None
