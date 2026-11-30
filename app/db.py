import json

import asyncpg

from config import settings
from db_schema import INIT_SQL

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
            dsn=settings.DATABASE_URL,
            min_size=1,
            max_size=10,
            init=_init_connection,
        )
        async with _pool.acquire() as conn:
            await conn.execute("SELECT pg_advisory_lock(7342901)")
            try:
                await conn.execute(INIT_SQL)
            finally:
                await conn.execute("SELECT pg_advisory_unlock(7342901)")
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


async def enqueue_update(update_key: str, payload: dict) -> bool:
    async with get_db_pool().acquire() as conn:
        inserted = await conn.fetchval(
            """
            INSERT INTO inbox_updates (update_key, payload)
            VALUES ($1, $2::jsonb)
            ON CONFLICT (update_key) DO NOTHING
            RETURNING id
            """,
            update_key,
            json.dumps(payload, ensure_ascii=False, default=str),
        )
    return inserted is not None


async def recover_stuck_updates() -> None:
    async with get_db_pool().acquire() as conn:
        await conn.execute(
            """
            UPDATE inbox_updates
            SET status = 'pending', available_at = NOW()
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
            SET status = 'done', processed_at = NOW(), last_error = NULL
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
                last_error = $2
            WHERE id = $1
            """,
            update_id,
            error[:2000],
        )
