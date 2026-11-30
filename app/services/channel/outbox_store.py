from dataclasses import dataclass

from db import get_db_pool


@dataclass(frozen=True)
class QueuedPublication:
    outbox_id: int | None
    status: str
    mid: str | None = None
    url: str | None = None


class OutboxStateError(RuntimeError):
    """Publication cannot be enqueued for the current business state."""


def publication_result(row: dict | None) -> QueuedPublication | None:
    if row is None:
        return None
    return QueuedPublication(
        outbox_id=int(row["id"]),
        status=row["status"],
        mid=row.get("channel_mid"),
        url=row.get("url"),
    )


async def get_publication_by_key(idempotency_key: str) -> dict | None:
    async with get_db_pool().acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM channel_publication_outbox WHERE idempotency_key = $1",
            idempotency_key,
        )
    return dict(row) if row else None


async def get_publication_for_request(request_id: int) -> dict | None:
    async with get_db_pool().acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM channel_publication_outbox WHERE request_id = $1 ORDER BY id DESC LIMIT 1",
            request_id,
        )
    return dict(row) if row else None


async def get_publication(outbox_id: int) -> dict | None:
    async with get_db_pool().acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM channel_publication_outbox WHERE id = $1",
            outbox_id,
        )
    return dict(row) if row else None


async def has_active_request_mutation(request_id: int) -> bool:
    async with get_db_pool().acquire() as conn:
        value = await conn.fetchval(
            """
            SELECT EXISTS (
                SELECT 1 FROM channel_publication_outbox
                WHERE request_id = $1 AND operation IN ('edit','delete')
                  AND status IN ('pending','sending','uncertain')
            )
            """,
            request_id,
        )
    return bool(value)


async def list_publications(status: str | None = None, limit: int = 50) -> list[dict]:
    async with get_db_pool().acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, idempotency_key, kind, operation, request_id, admin_user_id, status,
                   attempts, available_at, locked_at, channel_mid, url, notify_mid, last_error,
                   created_at, updated_at, sent_at
            FROM channel_publication_outbox
            WHERE ($1::text IS NULL OR status = $1)
            ORDER BY id DESC LIMIT $2
            """,
            status,
            limit,
        )
    return [dict(row) for row in rows]


async def claim_next_publication(lease_token: str) -> dict | None:
    async with get_db_pool().acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE channel_publication_outbox
            SET status = 'sending', attempts = attempts + 1,
                locked_at = NOW(), locked_by = $1, updated_at = NOW(), last_error = NULL
            WHERE id = (
                SELECT id FROM channel_publication_outbox
                WHERE status = 'pending' AND available_at <= NOW()
                ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1
            )
            RETURNING *
            """,
            lease_token,
        )
    return dict(row) if row else None


async def claim_uncertain_mutation(outbox_id: int, lease_token: str) -> dict | None:
    async with get_db_pool().acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE channel_publication_outbox
            SET status = 'sending', attempts = attempts + 1,
                locked_at = NOW(), locked_by = $2, updated_at = NOW(), last_error = NULL
            WHERE id = $1 AND status = 'uncertain' AND operation IN ('edit','delete')
              AND target_mid IS NOT NULL
            RETURNING *
            """,
            outbox_id,
            lease_token,
        )
    return dict(row) if row else None


async def recover_expired_publications() -> int:
    async with get_db_pool().acquire() as conn:
        rows = await conn.fetch(
            """
            UPDATE channel_publication_outbox
            SET status = 'uncertain', updated_at = NOW(),
                last_error = 'lease expired before confirmed completion'
            WHERE status = 'sending' AND locked_at < NOW() - INTERVAL '120 seconds'
            RETURNING id
            """,
        )
    return len(rows)


async def pending_publication_count(conn, user_id: int) -> int:
    count = await conn.fetchval(
        """
        SELECT COUNT(*) FROM channel_publication_outbox
        WHERE notify_user_id = $1 AND status IN ('pending', 'sending', 'uncertain')
        """,
        user_id,
    )
    return int(count)


async def set_publication_notification(outbox_id: int, mid: str, text: str) -> None:
    async with get_db_pool().acquire() as conn:
        await conn.execute(
            """
            UPDATE channel_publication_outbox
            SET notify_mid = $2, notify_text = $3, updated_at = NOW()
            WHERE id = $1 AND notified_at IS NULL
            """,
            outbox_id,
            mid,
            text,
        )


async def list_unnotified_publications(limit: int = 20) -> list[dict]:
    async with get_db_pool().acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT * FROM channel_publication_outbox
            WHERE notified_at IS NULL AND status IN ('sent', 'failed', 'uncertain')
              AND (notify_mid IS NOT NULL OR updated_at < NOW() - INTERVAL '10 seconds')
            ORDER BY updated_at, id LIMIT $1
            """,
            limit,
        )
    return [dict(row) for row in rows]


async def mark_publication_notified(outbox_id: int) -> None:
    async with get_db_pool().acquire() as conn:
        await conn.execute(
            "UPDATE channel_publication_outbox SET notified_at = NOW() WHERE id = $1 AND notified_at IS NULL",
            outbox_id,
        )
