from db import get_db_pool


async def get_or_create_user(user_id: int) -> dict:
    pool = get_db_pool()
    async with pool.acquire() as conn:
        await conn.execute("INSERT INTO users (user_id) VALUES ($1) ON CONFLICT (user_id) DO NOTHING", user_id)
        row = await conn.fetchrow("SELECT user_id, created_at FROM users WHERE user_id = $1", user_id)
        return dict(row)
