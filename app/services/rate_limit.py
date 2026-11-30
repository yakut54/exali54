from db import get_db_pool


async def allow_request(key: str, limit: int, window_seconds: int) -> bool:
    async with get_db_pool().acquire() as conn:
        count = await conn.fetchval(
            """
            INSERT INTO rate_limits (rate_key, request_count, reset_at)
            VALUES ($1, 1, NOW() + make_interval(secs => $2))
            ON CONFLICT (rate_key) DO UPDATE
                SET request_count = CASE WHEN rate_limits.reset_at <= NOW() THEN 1
                    ELSE rate_limits.request_count + 1 END,
                    reset_at = CASE WHEN rate_limits.reset_at <= NOW()
                        THEN NOW() + make_interval(secs => $2) ELSE rate_limits.reset_at END
            RETURNING request_count
            """,
            key,
            window_seconds,
        )
    return int(count) <= limit
