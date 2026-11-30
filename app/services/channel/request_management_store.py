from db import get_db_pool
from services.channel.dto import ParsedChannelRequest
from services.channel.metrics import ChannelRequestMetrics
from services.channel.request_management_models import pending_payload


async def prepare_pending_edit(
    request_id: int,
    user_id: int,
    raw_text: str,
    parsed: ParsedChannelRequest,
    formatted_text: str,
    metrics: ChannelRequestMetrics,
    attachments: list[dict],
) -> int | None:
    payload = pending_payload(raw_text, parsed, formatted_text, metrics, attachments)
    async with get_db_pool().acquire() as conn:
        revision = await conn.fetchval(
            """
            UPDATE channel_requests
            SET pending_edit = $3::jsonb, pending_edit_revision = pending_edit_revision + 1,
                updated_at = NOW()
            WHERE id = $1 AND user_id = $2 AND status = 'published'
              AND NOT EXISTS (
                  SELECT 1 FROM channel_publication_outbox
                  WHERE request_id = $1 AND operation IN ('edit','delete')
                    AND status IN ('pending','sending','uncertain')
              )
            RETURNING pending_edit_revision
            """,
            request_id,
            user_id,
            payload,
        )
    return int(revision) if revision is not None else None


async def get_pending_edit(request_id: int, user_id: int) -> dict | None:
    async with get_db_pool().acquire() as conn:
        row = await conn.fetchrow(
            "SELECT pending_edit, pending_edit_revision, version FROM channel_requests "
            "WHERE id = $1 AND user_id = $2 AND status = 'published'",
            request_id,
            user_id,
        )
    return dict(row) if row and row["pending_edit"] else None


async def cancel_pending_edit(request_id: int, user_id: int, revision: int) -> bool:
    async with get_db_pool().acquire() as conn:
        result = await conn.execute(
            """
            UPDATE channel_requests SET pending_edit = NULL, updated_at = NOW()
            WHERE id = $1 AND user_id = $2 AND status = 'published' AND pending_edit_revision = $3
              AND NOT EXISTS (
                  SELECT 1 FROM channel_publication_outbox
                  WHERE request_id = $1 AND operation IN ('edit','delete')
                    AND status IN ('pending','sending','uncertain')
              )
            """,
            request_id,
            user_id,
            revision,
        )
    return result.endswith("UPDATE 1")


async def _apply_pending_edit(conn, request_id: int, user_id: int, revision: int) -> bool:
    row = await conn.fetchrow(
        """
        SELECT pending_edit FROM channel_requests
        WHERE id = $1 AND user_id = $2 AND status = 'published' AND pending_edit_revision = $3
        FOR UPDATE
        """,
        request_id,
        user_id,
        revision,
    )
    if row is None:
        return False
    payload = row["pending_edit"]
    await conn.execute(
        """
        UPDATE channel_requests
        SET raw_text = $2, parsed_data = $3::jsonb, formatted_text = $4, type = $5,
            distance_km = $6, is_distance_approx = $7, rate_per_km = $8,
            attachments = $9::jsonb, version = version + 1,
            pending_edit = NULL, updated_at = NOW()
        WHERE id = $1
        """,
        request_id,
        payload["raw_text"],
        payload["parsed_data"],
        payload["formatted_text"],
        payload["type"],
        payload["distance_km"],
        payload["is_distance_approx"],
        payload["rate_per_km"],
        payload["attachments"],
    )
    await conn.execute(
        """
        UPDATE channel_posts SET text = $2, attachments = $3::jsonb, kind = $4,
            request_version = request_version + 1, updated_at = NOW()
        WHERE request_id = $1
        """,
        request_id,
        payload["formatted_text"],
        payload["attachments"],
        payload["type"],
    )
    return True


async def apply_pending_edit(request_id: int, user_id: int, revision: int, conn=None) -> bool:
    if conn is not None:
        return await _apply_pending_edit(conn, request_id, user_id, revision)
    async with get_db_pool().acquire() as own_conn, own_conn.transaction():
        return await _apply_pending_edit(own_conn, request_id, user_id, revision)
