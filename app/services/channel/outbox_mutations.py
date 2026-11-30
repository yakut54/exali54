from config import settings
from db import get_db_pool
from observability import PUBLICATION_ENQUEUE
from services.channel.outbox_store import (
    OutboxStateError,
    QueuedPublication,
    pending_publication_count,
    publication_result,
)


def _result(row: dict) -> QueuedPublication:
    result = publication_result(row)
    if result is None:
        raise RuntimeError("Publication row is missing")
    return result


async def _enqueue(
    request_id: int,
    user_id: int,
    *,
    operation: str,
    channel_chat_id: int,
    key: str | None,
    payload: dict,
    pending_revision: int | None = None,
) -> QueuedPublication | None:
    async with get_db_pool().acquire() as conn, conn.transaction():
        request = await conn.fetchrow(
            "SELECT * FROM channel_requests WHERE id = $1 AND user_id = $2 FOR UPDATE",
            request_id,
            user_id,
        )
        if (
            request is None
            or request["status"] != "published"
            or not request.get("channel_mid")
            or request["channel_chat_id"] != channel_chat_id
        ):
            return None
        if operation == "edit" and request["pending_edit_revision"] != pending_revision:
            return None
        if key is None:
            version_key = pending_revision if operation == "edit" else request["version"]
            key = f"channel-request:{request_id}:{operation}:{version_key}"
        existing = await conn.fetchrow(
            "SELECT * FROM channel_publication_outbox WHERE idempotency_key = $1",
            key,
        )
        if existing:
            PUBLICATION_ENQUEUE.labels(request["type"], "duplicate").inc()
            return _result(dict(existing))
        active = await conn.fetchrow(
            """
            SELECT id FROM channel_publication_outbox
            WHERE request_id = $1 AND operation IN ('edit','delete')
              AND status IN ('pending','sending','uncertain')
            """,
            request_id,
        )
        if active:
            PUBLICATION_ENQUEUE.labels(request["type"], "blocked").inc()
            return None
        if await pending_publication_count(conn, user_id) >= settings.MAX_PENDING_PUBLICATIONS:
            PUBLICATION_ENQUEUE.labels(request["type"], "blocked").inc()
            raise OutboxStateError("Too many pending publications")
        row = await conn.fetchrow(
            """
            INSERT INTO channel_publication_outbox (
                idempotency_key, kind, request_id, notify_user_id, channel_chat_id,
                payload, status, operation, request_version, target_mid
            ) VALUES ($1, $2, $3, $4, $5, $6::jsonb, 'pending', $7, $8, $9)
            RETURNING *
            """,
            key,
            request["type"],
            request_id,
            user_id,
            channel_chat_id,
            payload,
            operation,
            request["version"],
            request["channel_mid"],
        )
        PUBLICATION_ENQUEUE.labels(request["type"], "created").inc()
    return _result(dict(row))


async def enqueue_channel_request_edit(
    request_id: int,
    user_id: int,
    *,
    channel_chat_id: int,
    buttons: list[list[dict]],
) -> QueuedPublication | None:
    async with get_db_pool().acquire() as conn:
        row = await conn.fetchrow(
            "SELECT pending_edit, pending_edit_revision FROM channel_requests "
            "WHERE id = $1 AND user_id = $2 AND status = 'published'",
            request_id,
            user_id,
        )
    if row is None or not row["pending_edit"]:
        return None
    pending = row["pending_edit"]
    return await _enqueue(
        request_id,
        user_id,
        operation="edit",
        channel_chat_id=channel_chat_id,
        key=None,
        payload={
            "text": pending["formatted_text"],
            "attachments": pending["attachments"],
            "buttons": buttons,
            "pending_revision": row["pending_edit_revision"],
        },
        pending_revision=row["pending_edit_revision"],
    )


async def enqueue_channel_request_delete(
    request_id: int,
    user_id: int,
    *,
    channel_chat_id: int,
) -> QueuedPublication | None:
    return await _enqueue(
        request_id,
        user_id,
        operation="delete",
        channel_chat_id=channel_chat_id,
        key=None,
        payload={"text": "", "attachments": [], "buttons": []},
    )
