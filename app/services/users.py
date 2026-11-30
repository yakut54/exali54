from db import get_db_pool


async def get_or_create_user(user_id: int) -> dict:
    async with get_db_pool().acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO users (user_id, last_seen_at)
            VALUES ($1, NOW())
            ON CONFLICT (user_id) DO UPDATE SET last_seen_at = NOW()
            RETURNING user_id, created_at, last_seen_at
            """,
            user_id,
        )
        return dict(row)
