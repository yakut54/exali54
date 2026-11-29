import json
from dataclasses import asdict

from config import settings
from db import get_db_pool

from services.channel.metrics import ChannelRequestMetrics
from services.channel.request_parser import ParsedChannelRequest


def _parsed_to_dict(parsed: ParsedChannelRequest) -> dict:
    data = asdict(parsed)
    for key in ("weight_t", "rate_value"):
        if data[key] is not None:
            data[key] = str(data[key])
    return data


async def create_channel_request(
    user_id: int,
    raw_text: str,
    parsed: ParsedChannelRequest,
    formatted_text: str,
    metrics: ChannelRequestMetrics,
) -> int:
    async with get_db_pool().acquire() as conn:
        request_id = await conn.fetchval(
            """
            INSERT INTO channel_requests (
                user_id, type, raw_text, parsed_data, formatted_text,
                distance_km, is_distance_approx, rate_per_km, status
            )
            VALUES ($1, $2, $3, $4::jsonb, $5, $6, $7, $8, 'ready')
            RETURNING id
            """,
            user_id,
            parsed.type,
            raw_text,
            json.dumps(_parsed_to_dict(parsed), ensure_ascii=False),
            formatted_text,
            metrics.distance_km,
            metrics.is_distance_approx,
            metrics.rate_per_km,
        )
    return int(request_id)


async def get_channel_request(request_id: int, user_id: int) -> dict | None:
    async with get_db_pool().acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM channel_requests WHERE id = $1 AND user_id = $2",
            request_id,
            user_id,
        )
    return dict(row) if row else None


async def claim_channel_request_for_publish(request_id: int, user_id: int) -> dict | None:
    async with get_db_pool().acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE channel_requests
            SET status = 'publishing', updated_at = NOW()
            WHERE id = $1 AND user_id = $2 AND status = 'ready'
            RETURNING *
            """,
            request_id,
            user_id,
        )
    return dict(row) if row else None


async def complete_channel_publication(request_id: int, mid: str, url: str | None) -> None:
    async with get_db_pool().acquire() as conn:
        await conn.execute(
            """
            UPDATE channel_requests
            SET status = 'published', channel_chat_id = $2, channel_mid = $3,
                url = $4, published_at = NOW(), updated_at = NOW()
            WHERE id = $1
            """,
            request_id,
            settings.MAX_CHANNEL_ID,
            mid,
            url,
        )


async def fail_channel_publication(request_id: int) -> None:
    async with get_db_pool().acquire() as conn:
        await conn.execute(
            "UPDATE channel_requests SET status = 'failed', updated_at = NOW() WHERE id = $1",
            request_id,
        )


async def delete_ready_channel_request(request_id: int, user_id: int) -> bool:
    async with get_db_pool().acquire() as conn:
        result = await conn.execute(
            """
            DELETE FROM channel_requests
            WHERE id = $1 AND user_id = $2 AND status IN ('draft', 'ready', 'failed')
            """,
            request_id,
            user_id,
        )
    return result.endswith("DELETE 1")


async def record_channel_post(
    kind: str,
    request_id: int | None,
    admin_user_id: int | None,
    mid: str,
    url: str | None,
    text: str,
    attachments: list[dict] | None = None,
) -> None:
    async with get_db_pool().acquire() as conn:
        await conn.execute(
            """
            INSERT INTO channel_posts (
                kind, request_id, admin_user_id, channel_chat_id,
                channel_mid, url, text, attachments
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb)
            """,
            kind,
            request_id,
            admin_user_id,
            settings.MAX_CHANNEL_ID,
            mid,
            url,
            text,
            json.dumps(attachments or [], ensure_ascii=False),
        )
