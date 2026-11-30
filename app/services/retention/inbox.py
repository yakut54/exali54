from services.retention.actions_common import delete_action, update_action
from services.retention.models import CleanupAction
from services.retention.policy import RetentionPolicy


def actions(policy: RetentionPolicy) -> list[CleanupAction]:
    return [
        update_action(
            "inbox.done.scrub",
            "inbox",
            "inbox_updates",
            "payload = '{}'::jsonb, last_error = NULL, user_id = NULL",
            "status = 'done' AND finished_at <= NOW() - make_interval(days => $1) "
            "AND (payload <> '{}'::jsonb OR last_error IS NOT NULL OR user_id IS NOT NULL)",
            (policy.inbox_done_scrub_days,),
        ),
        delete_action(
            "inbox.done.delete",
            "inbox",
            "inbox_updates",
            "status = 'done' AND finished_at <= NOW() - make_interval(days => $1)",
            (policy.inbox_done_delete_days,),
        ),
        update_action(
            "inbox.failed.scrub",
            "inbox",
            "inbox_updates",
            "payload = '{}'::jsonb, last_error = NULL, user_id = NULL",
            "status = 'failed' AND finished_at <= NOW() - make_interval(days => $1) "
            "AND (payload <> '{}'::jsonb OR last_error IS NOT NULL OR user_id IS NOT NULL)",
            (policy.inbox_failed_scrub_days,),
        ),
        delete_action(
            "inbox.failed.delete",
            "inbox",
            "inbox_updates",
            "status = 'failed' AND finished_at <= NOW() - make_interval(days => $1)",
            (policy.inbox_failed_delete_days,),
        ),
        delete_action(
            "inbox.dedup.delete",
            "inbox",
            "inbox_dedup_keys",
            "received_at <= NOW() - make_interval(days => $1) "
            "AND NOT EXISTS (SELECT 1 FROM inbox_updates i WHERE i.update_key = t.update_key)",
            (policy.dedup_days,),
            key_column="update_key",
        ),
    ]
