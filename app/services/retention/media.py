from services.retention.actions_common import delete_action, update_action
from services.retention.models import CleanupAction
from services.retention.policy import RetentionPolicy


def actions(policy: RetentionPolicy) -> list[CleanupAction]:
    return [
        update_action(
            "media.draft.scrub",
            "media",
            "channel_request_attachments",
            "data = NULL, max_payload = NULL, status = 'scrubbed'",
            "status IN ('stored', 'uploaded') AND data IS NOT NULL "
            "AND updated_at <= NOW() - make_interval(days => $1) "
            "AND EXISTS (SELECT 1 FROM channel_requests r WHERE r.id = t.request_id "
            "AND r.status IN ('draft','ready','failed')) "
            "AND NOT EXISTS (SELECT 1 FROM user_states s "
            "WHERE s.channel_request_id = t.request_id AND s.state <> 'idle') "
            "AND NOT EXISTS (SELECT 1 FROM channel_publication_outbox o "
            "WHERE o.request_id = t.request_id AND o.status IN ('pending','sending','uncertain'))",
            (policy.request_draft_scrub_days,),
        ),
        update_action(
            "media.published.scrub",
            "media",
            "channel_request_attachments",
            "data = NULL, status = 'scrubbed'",
            "status IN ('stored', 'uploaded') AND data IS NOT NULL "
            "AND updated_at <= NOW() - make_interval(days => $1) "
            "AND EXISTS (SELECT 1 FROM channel_requests r WHERE r.id = t.request_id "
            "AND r.status IN ('published','deleted') AND r.pending_edit IS NULL) "
            "AND NOT EXISTS (SELECT 1 FROM channel_publication_outbox o "
            "WHERE o.request_id = t.request_id AND o.status IN ('pending','sending','uncertain'))",
            (policy.post_attachment_scrub_days,),
        ),
        delete_action(
            "media.deleted.delete",
            "media",
            "channel_request_attachments",
            "status = 'scrubbed' AND updated_at <= NOW() - make_interval(days => $1) "
            "AND EXISTS (SELECT 1 FROM channel_requests r WHERE r.id = t.request_id AND r.status = 'deleted')",
            (policy.request_failed_delete_days,),
        ),
    ]
