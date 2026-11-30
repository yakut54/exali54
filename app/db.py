import json

import asyncpg

from config import settings

_pool: asyncpg.Pool | None = None


async def _init_connection(conn: asyncpg.Connection) -> None:
    await conn.set_type_codec(
        "jsonb",
        schema="pg_catalog",
        encoder=json.dumps,
        decoder=json.loads,
    )


async def init_db_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(
            dsn=settings.database_url,
            min_size=1,
            max_size=10,
            init=_init_connection,
        )
    return _pool


async def close_db_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_db_pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("Database pool is not initialized")
    return _pool


async def enqueue_update(update_key: str, payload: dict, *, user_id: int | None = None) -> bool:
    async with get_db_pool().acquire() as conn, conn.transaction():
        dedup = await conn.fetchval(
            """
            INSERT INTO inbox_dedup_keys (update_key, received_at)
            VALUES ($1, NOW()) ON CONFLICT (update_key) DO NOTHING RETURNING update_key
            """,
            update_key,
        )
        if dedup is None:
            return False
        if user_id is not None and user_id > 0:
            await conn.execute("UPDATE users SET last_seen_at = NOW() WHERE user_id = $1", user_id)
        await conn.execute(
            "INSERT INTO inbox_updates (update_key, payload, user_id) VALUES ($1, $2::jsonb, $3)",
            update_key,
            payload,
            user_id,
        )
    return True


async def recover_stuck_updates() -> None:
    async with get_db_pool().acquire() as conn:
        await conn.execute(
            """
            UPDATE inbox_updates
            SET status = 'pending', available_at = NOW(), finished_at = NULL
            WHERE status = 'processing' AND started_at < NOW() - INTERVAL '5 minutes'
            """,
        )


async def claim_next_update() -> dict | None:
    async with get_db_pool().acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE inbox_updates
            SET status = 'processing',
                attempts = attempts + 1,
                started_at = NOW()
            WHERE id = (
                SELECT id
                FROM inbox_updates
                WHERE status = 'pending' AND available_at <= NOW()
                ORDER BY id
                FOR UPDATE SKIP LOCKED
                LIMIT 1
            )
            RETURNING *
            """,
        )
    return dict(row) if row else None


async def complete_update(update_id: int) -> None:
    async with get_db_pool().acquire() as conn:
        await conn.execute(
            """
            UPDATE inbox_updates
            SET status = 'done', processed_at = NOW(), finished_at = NOW(), last_error = NULL
            WHERE id = $1
            """,
            update_id,
        )


async def fail_update(update_id: int, error: str) -> None:
    async with get_db_pool().acquire() as conn:
        await conn.execute(
            """
            UPDATE inbox_updates
            SET status = CASE WHEN attempts >= 5 THEN 'failed' ELSE 'pending' END,
                available_at = CASE WHEN attempts >= 5 THEN NOW() ELSE NOW() + attempts * INTERVAL '30 seconds' END,
                finished_at = CASE WHEN attempts >= 5 THEN NOW() ELSE NULL END,
                last_error = $2
            WHERE id = $1
            """,
            update_id,
            error[:2000],
        )
