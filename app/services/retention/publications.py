from services.retention.actions_common import delete_action, update_action
from services.retention.models import CleanupAction
from services.retention.policy import RetentionPolicy

_SENT_GUARD = (
    "(t.notify_user_id IS NULL OR t.notified_at IS NOT NULL) AND EXISTS ("
    "SELECT 1 FROM channel_posts p WHERE p.id = t.channel_post_id "
    "OR (p.channel_chat_id = t.channel_chat_id AND p.channel_mid = t.channel_mid))"
)
_POST_GUARD = (
    "NOT EXISTS (SELECT 1 FROM channel_publication_outbox o "
    "WHERE o.channel_post_id = t.id "
    "OR (o.channel_chat_id = t.channel_chat_id AND o.channel_mid = t.channel_mid))"
)


def actions(policy: RetentionPolicy) -> list[CleanupAction]:
    return [
        update_action(
            "outbox.sent.scrub",
            "outbox",
            "channel_publication_outbox",
            "payload = '{}'::jsonb, notify_text = NULL, notify_mid = NULL, last_error = NULL",
            f"status = 'sent' AND sent_at <= NOW() - make_interval(days => $1) AND {_SENT_GUARD} "
            "AND (payload <> '{}'::jsonb OR notify_text IS NOT NULL OR notify_mid IS NOT NULL "
            "OR last_error IS NOT NULL)",
            (policy.outbox_sent_scrub_days,),
        ),
        delete_action(
            "outbox.sent.delete",
            "outbox",
            "channel_publication_outbox",
            f"status = 'sent' AND sent_at <= NOW() - make_interval(days => $1) AND {_SENT_GUARD}",
            (policy.outbox_sent_delete_days,),
        ),
        delete_action(
            "outbox.failed.delete",
            "outbox",
            "channel_publication_outbox",
            "status = 'failed' AND updated_at <= NOW() - make_interval(days => $1) "
            "AND (t.notify_user_id IS NULL OR t.notified_at IS NOT NULL)",
            (policy.outbox_failed_delete_days,),
        ),
        update_action(
            "posts.attachments.scrub",
            "posts",
            "channel_posts",
            "attachments = '[]'::jsonb",
            f"created_at <= NOW() - make_interval(days => $1) AND {_POST_GUARD} "
            "AND attachments <> '[]'::jsonb",
            (policy.post_attachment_scrub_days,),
        ),
        delete_action(
            "posts.delete",
            "posts",
            "channel_posts",
            f"created_at <= NOW() - make_interval(days => $1) AND {_POST_GUARD}",
            (policy.post_delete_days,),
        ),
    ]
