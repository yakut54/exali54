from services.retention.actions_common import delete_action, update_action
from services.retention.models import CleanupAction
from services.retention.policy import RetentionPolicy

_NO_OUTBOX = "NOT EXISTS (SELECT 1 FROM channel_publication_outbox o WHERE o.request_id = t.id)"
_NO_ACTIVE_OUTBOX = (
    "NOT EXISTS (SELECT 1 FROM channel_publication_outbox o "
    "WHERE o.request_id = t.id AND o.status IN ('pending','sending','uncertain'))"
)
_NO_STATE = "NOT EXISTS (SELECT 1 FROM user_states s WHERE s.channel_request_id = t.id)"
_AUDIT_EXISTS = (
    "EXISTS (SELECT 1 FROM channel_posts p WHERE p.request_id = t.id "
    "OR (p.channel_chat_id = t.channel_chat_id AND p.channel_mid = t.channel_mid))"
)


def actions(policy: RetentionPolicy) -> list[CleanupAction]:
    return [
        update_action(
            "requests.draft.scrub",
            "requests",
            "channel_requests",
            "raw_text = '', parsed_data = '{}'::jsonb",
            f"status IN ('draft', 'ready') AND updated_at <= NOW() - make_interval(days => $1) "
            f"AND {_NO_OUTBOX} AND {_NO_STATE} AND (raw_text <> '' OR parsed_data <> '{{}}'::jsonb)",
            (policy.request_draft_scrub_days,),
        ),
        delete_action(
            "requests.draft.delete",
            "requests",
            "channel_requests",
            f"status IN ('draft', 'ready') AND updated_at <= NOW() - make_interval(days => $1) "
            f"AND {_NO_OUTBOX} AND {_NO_STATE}",
            (policy.request_draft_delete_days,),
        ),
        update_action(
            "requests.failed.scrub",
            "requests",
            "channel_requests",
            "raw_text = '', parsed_data = '{}'::jsonb, formatted_text = NULL",
            f"status = 'failed' AND updated_at <= NOW() - make_interval(days => $1) "
            f"AND {_NO_OUTBOX} AND {_NO_STATE} "
            "AND (raw_text <> '' OR parsed_data <> '{}'::jsonb OR formatted_text IS NOT NULL)",
            (policy.request_failed_scrub_days,),
        ),
        delete_action(
            "requests.failed.delete",
            "requests",
            "channel_requests",
            f"status = 'failed' AND updated_at <= NOW() - make_interval(days => $1) "
            f"AND {_NO_OUTBOX} AND {_NO_STATE}",
            (policy.request_failed_delete_days,),
        ),
        update_action(
            "requests.published.scrub",
            "requests",
            "channel_requests",
            "raw_text = '', parsed_data = '{}'::jsonb, formatted_text = NULL",
            f"status = 'published' AND published_at <= NOW() - make_interval(days => $1) "
            f"AND {_AUDIT_EXISTS} AND (raw_text <> '' OR parsed_data <> '{{}}'::jsonb "
            "OR formatted_text IS NOT NULL)",
            (policy.request_published_scrub_days,),
        ),
        delete_action(
            "requests.published.delete",
            "requests",
            "channel_requests",
            f"status = 'published' AND published_at <= NOW() - make_interval(days => $1) "
            f"AND {_AUDIT_EXISTS} AND {_NO_OUTBOX} AND {_NO_STATE}",
            (policy.request_published_delete_days,),
        ),
        update_action(
            "requests.deleted.scrub",
            "requests",
            "channel_requests",
            "raw_text = '', parsed_data = '{}'::jsonb, formatted_text = NULL, "
            "pending_edit = NULL, attachments = '[]'::jsonb",
            f"status = 'deleted' AND updated_at <= NOW() - make_interval(days => $1) "
            f"AND {_NO_ACTIVE_OUTBOX} AND {_NO_STATE}",
            (policy.request_failed_scrub_days,),
        ),
        delete_action(
            "requests.deleted.delete",
            "requests",
            "channel_requests",
            f"status = 'deleted' AND updated_at <= NOW() - make_interval(days => $1) "
            f"AND {_NO_OUTBOX} AND {_NO_STATE}",
            (policy.request_failed_delete_days,),
        ),
    ]
