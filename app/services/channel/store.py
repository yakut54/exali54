import json
from dataclasses import asdict

from db import get_db_pool
from services.channel.dto import ParsedChannelRequest
from services.channel.metrics import ChannelRequestMetrics


def _parsed_to_dict(parsed: ParsedChannelRequest) -> dict:
    return asdict(parsed)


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
            json.dumps(_parsed_to_dict(parsed), ensure_ascii=False, default=str),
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


async def delete_ready_channel_request(request_id: int, user_id: int) -> bool:
    async with get_db_pool().acquire() as conn:
        result = await conn.execute(
            """
            DELETE FROM channel_requests
            WHERE id = $1 AND user_id = $2 AND status IN ('draft', 'ready')
              AND NOT EXISTS (
                  SELECT 1 FROM channel_publication_outbox WHERE request_id = channel_requests.id
              )
            """,
            request_id,
            user_id,
        )
    return result.endswith("DELETE 1")
