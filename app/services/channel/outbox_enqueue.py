from config import settings
from db import get_db_pool
from services.channel.outbox_store import (
    OutboxStateError,
    QueuedPublication,
    pending_publication_count,
    publication_result,
)


def _required_result(row: dict) -> QueuedPublication:
    result = publication_result(row)
    if result is None:
        raise RuntimeError("Publication row is missing")
    return result


async def enqueue_channel_request_publication(
    request_id: int,
    user_id: int,
    *,
    channel_chat_id: int,
    text: str,
    buttons: list[list[dict]],
) -> QueuedPublication | None:
    payload = {"text": text, "attachments": [], "buttons": buttons}
    async with get_db_pool().acquire() as conn, conn.transaction():
        request = await conn.fetchrow(
            "SELECT * FROM channel_requests WHERE id = $1 AND user_id = $2 FOR UPDATE",
            request_id,
            user_id,
        )
        if request is None:
            return None
        existing = await conn.fetchrow(
            "SELECT * FROM channel_publication_outbox WHERE request_id = $1",
            request_id,
        )
        if existing:
            return _required_result(dict(existing))
        if request["status"] == "published":
            return QueuedPublication(None, "published", request["channel_mid"], request["url"])
        if request["status"] in ("publishing", "failed"):
            return QueuedPublication(None, "uncertain")
        if request["status"] != "ready":
            return None
        if await pending_publication_count(conn, user_id) >= settings.MAX_PENDING_PUBLICATIONS:
            raise OutboxStateError("Too many pending publications")
        row = await conn.fetchrow(
            """
                INSERT INTO channel_publication_outbox (
                    idempotency_key, kind, request_id, notify_user_id,
                    channel_chat_id, payload, status
                ) VALUES ($1, $2, $3, $4, $5, $6::jsonb, 'pending')
                RETURNING *
                """,
            f"channel-request:{request_id}",
            request["type"],
            request_id,
            user_id,
            channel_chat_id,
            payload,
        )
        await conn.execute(
            "UPDATE channel_requests SET status = 'publishing', updated_at = NOW() WHERE id = $1",
            request_id,
        )
    return _required_result(dict(row))


async def enqueue_admin_publication(
    *,
    idempotency_key: str,
    admin_user_id: int,
    channel_chat_id: int,
    text: str,
    attachments: list[dict],
    buttons: list[list[dict]],
    expected_revision: int | None,
) -> QueuedPublication:
    payload = {"text": text, "attachments": attachments, "buttons": buttons}
    async with get_db_pool().acquire() as conn, conn.transaction():
        existing = await conn.fetchrow(
            "SELECT * FROM channel_publication_outbox WHERE idempotency_key = $1",
            idempotency_key,
        )
        if existing:
            return _required_result(dict(existing))
        if await pending_publication_count(conn, admin_user_id) >= settings.MAX_PENDING_PUBLICATIONS:
            raise OutboxStateError("Too many pending publications")
        if expected_revision is not None:
            state = await conn.fetchrow(
                "SELECT revision FROM user_states WHERE user_id = $1 FOR UPDATE",
                admin_user_id,
            )
            if state is None or state["revision"] != expected_revision:
                raise OutboxStateError("Admin dialog changed while the post was being prepared")
        row = await conn.fetchrow(
            """
                INSERT INTO channel_publication_outbox (
                    idempotency_key, kind, admin_user_id, notify_user_id,
                    channel_chat_id, payload, status
                ) VALUES ($1, 'admin', $2, $2, $3, $4::jsonb, 'pending')
                ON CONFLICT (idempotency_key) DO NOTHING RETURNING *
                """,
            idempotency_key,
            admin_user_id,
            channel_chat_id,
            payload,
        )
        if row is None:
            existing = await conn.fetchrow(
                "SELECT * FROM channel_publication_outbox WHERE idempotency_key = $1",
                idempotency_key,
            )
            return _required_result(dict(existing))
        if expected_revision is not None:
            await conn.execute(
                """
                    UPDATE user_states SET state = 'idle', context = '{}'::jsonb,
                        revision = revision + 1, updated_at = NOW()
                    WHERE user_id = $1 AND revision = $2
                    """,
                admin_user_id,
                expected_revision,
            )
    return _required_result(dict(row))
