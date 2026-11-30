import json
from dataclasses import asdict

from db import get_db_pool
from services.channel.dto import ParsedChannelRequest
from services.channel.metrics import ChannelRequestMetrics


def _parsed_to_dict(parsed: ParsedChannelRequest) -> dict:
    return asdict(parsed)


async def ensure_channel_request_draft(user_id: int, creation_key: str, raw_text: str) -> int:
    async with get_db_pool().acquire() as conn:
        request_id = await conn.fetchval(
            """
            INSERT INTO channel_requests (user_id, type, raw_text, status, creation_key)
            VALUES ($1, NULL, $2, 'draft', $3)
            ON CONFLICT (user_id, creation_key) WHERE creation_key IS NOT NULL
            DO NOTHING RETURNING id
            """,
            user_id,
            raw_text,
            creation_key,
        )
        if request_id is None:
            request_id = await conn.fetchval(
                "SELECT id FROM channel_requests WHERE user_id = $1 AND creation_key = $2",
                user_id,
                creation_key,
            )
    return int(request_id)


async def save_channel_request_draft(
    request_id: int,
    user_id: int,
    raw_text: str,
    parsed: ParsedChannelRequest | None,
    formatted_text: str | None,
    metrics: ChannelRequestMetrics | None,
    attachments: list[dict],
    status: str = "ready",
) -> bool:
    async with get_db_pool().acquire() as conn:
        result = await conn.execute(
            """
            UPDATE channel_requests
            SET type = $3, raw_text = $4, parsed_data = $5::jsonb, formatted_text = $6,
                distance_km = $7, is_distance_approx = $8, rate_per_km = $9,
                attachments = $10::jsonb, status = $11, version = version + 1, updated_at = NOW()
            WHERE id = $1 AND user_id = $2 AND status IN ('draft', 'ready', 'failed')
              AND NOT EXISTS (
                  SELECT 1 FROM channel_publication_outbox
                  WHERE request_id = $1 AND status IN ('pending','sending','uncertain')
              )
            """,
            request_id,
            user_id,
            parsed.type if parsed else None,
            raw_text,
            json.dumps(_parsed_to_dict(parsed), ensure_ascii=False, default=str) if parsed else {},
            formatted_text,
            metrics.distance_km if metrics else None,
            metrics.is_distance_approx if metrics else False,
            metrics.rate_per_km if metrics else None,
            attachments,
            status,
        )
    return result.endswith("UPDATE 1")


async def create_channel_request(
    user_id: int,
    creation_key: str,
    raw_text: str,
    parsed: ParsedChannelRequest,
    formatted_text: str,
    metrics: ChannelRequestMetrics,
    attachments: list[dict] | None = None,
) -> int:
    request_id = await ensure_channel_request_draft(user_id, creation_key, raw_text)
    await save_channel_request_draft(
        request_id,
        user_id,
        raw_text,
        parsed,
        formatted_text,
        metrics,
        attachments or [],
    )
    return request_id


async def get_channel_request(request_id: int, user_id: int) -> dict | None:
    async with get_db_pool().acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM channel_requests WHERE id = $1 AND user_id = $2",
            request_id,
            user_id,
        )
    return dict(row) if row else None


async def list_channel_requests(user_id: int, limit: int = 5) -> list[dict]:
    async with get_db_pool().acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, type, status, formatted_text, attachments, version, updated_at
            FROM channel_requests WHERE user_id = $1
            ORDER BY updated_at DESC, id DESC LIMIT $2
            """,
            user_id,
            limit,
        )
    return [dict(row) for row in rows]


async def soft_delete_draft(request_id: int, user_id: int) -> bool:
    async with get_db_pool().acquire() as conn:
        result = await conn.execute(
            """
            UPDATE channel_requests SET status = 'deleted', deleted_at = NOW(), updated_at = NOW()
            WHERE id = $1 AND user_id = $2 AND status IN ('draft', 'ready', 'failed')
              AND NOT EXISTS (
                  SELECT 1 FROM channel_publication_outbox
                  WHERE request_id = $1 AND status IN ('pending','sending','uncertain')
              )
            """,
            request_id,
            user_id,
        )
    return result.endswith("UPDATE 1")
