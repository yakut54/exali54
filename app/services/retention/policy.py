from dataclasses import dataclass

from config import settings


@dataclass(frozen=True)
class RetentionPolicy:
    inbox_done_scrub_days: int = 1
    inbox_done_delete_days: int = 7
    inbox_failed_scrub_days: int = 30
    inbox_failed_delete_days: int = 90
    dedup_days: int = 400
    outbox_sent_scrub_days: int = 30
    outbox_sent_delete_days: int = 365
    outbox_failed_delete_days: int = 90
    request_draft_scrub_days: int = 7
    request_draft_delete_days: int = 30
    request_failed_scrub_days: int = 30
    request_failed_delete_days: int = 90
    request_published_scrub_days: int = 90
    request_published_delete_days: int = 730
    post_attachment_scrub_days: int = 90
    post_delete_days: int = 1095
    idle_state_scrub_days: int = 30
    idle_state_delete_days: int = 180
    user_delete_days: int = 365
    route_cache_delete_days: int = 30
    channel_admin_delete_days: int = 1

    @classmethod
    def from_settings(cls) -> "RetentionPolicy":
        return cls(
            inbox_done_scrub_days=settings.RETENTION_INBOX_DONE_SCRUB_DAYS,
            inbox_done_delete_days=settings.RETENTION_INBOX_DONE_DELETE_DAYS,
            inbox_failed_scrub_days=settings.RETENTION_INBOX_FAILED_SCRUB_DAYS,
            inbox_failed_delete_days=settings.RETENTION_INBOX_FAILED_DELETE_DAYS,
            dedup_days=settings.RETENTION_DEDUP_DAYS,
            outbox_sent_scrub_days=settings.RETENTION_OUTBOX_SENT_SCRUB_DAYS,
            outbox_sent_delete_days=settings.RETENTION_OUTBOX_SENT_DELETE_DAYS,
            outbox_failed_delete_days=settings.RETENTION_OUTBOX_FAILED_DELETE_DAYS,
            request_draft_scrub_days=settings.RETENTION_REQUEST_DRAFT_SCRUB_DAYS,
            request_draft_delete_days=settings.RETENTION_REQUEST_DRAFT_DELETE_DAYS,
            request_failed_scrub_days=settings.RETENTION_REQUEST_FAILED_SCRUB_DAYS,
            request_failed_delete_days=settings.RETENTION_REQUEST_FAILED_DELETE_DAYS,
            request_published_scrub_days=settings.RETENTION_REQUEST_PUBLISHED_SCRUB_DAYS,
            request_published_delete_days=settings.RETENTION_REQUEST_PUBLISHED_DELETE_DAYS,
            post_attachment_scrub_days=settings.RETENTION_POST_ATTACHMENT_SCRUB_DAYS,
            post_delete_days=settings.RETENTION_POST_DELETE_DAYS,
            idle_state_scrub_days=settings.RETENTION_IDLE_STATE_SCRUB_DAYS,
            idle_state_delete_days=settings.RETENTION_IDLE_STATE_DELETE_DAYS,
            user_delete_days=settings.RETENTION_USER_DELETE_DAYS,
            route_cache_delete_days=settings.RETENTION_ROUTE_CACHE_DELETE_DAYS,
            channel_admin_delete_days=settings.RETENTION_CHANNEL_ADMIN_DELETE_DAYS,
        )

    def validate(self) -> None:
        for name, value in vars(self).items():
            if not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if self.inbox_done_scrub_days > self.inbox_done_delete_days:
            raise ValueError("inbox_done_scrub_days must not exceed inbox_done_delete_days")
        if self.inbox_failed_scrub_days > self.inbox_failed_delete_days:
            raise ValueError("inbox_failed_scrub_days must not exceed inbox_failed_delete_days")
        if self.request_draft_scrub_days > self.request_draft_delete_days:
            raise ValueError("request_draft_scrub_days must not exceed request_draft_delete_days")
        if self.request_failed_scrub_days > self.request_failed_delete_days:
            raise ValueError("request_failed_scrub_days must not exceed request_failed_delete_days")
        if self.outbox_sent_scrub_days > self.outbox_sent_delete_days:
            raise ValueError("outbox_sent_scrub_days must not exceed outbox_sent_delete_days")
        if self.dedup_days <= self.outbox_sent_delete_days:
            raise ValueError("dedup_days must exceed outbox_sent_delete_days")
