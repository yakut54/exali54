import json

from db import get_db_pool


async def set_user_state(
    user_id: int,
    state: str,
    channel_request_id: int | None = None,
    context: dict | None = None,
) -> int:
    pool = get_db_pool()
    context_json = json.dumps(context or {}, ensure_ascii=False)
    async with pool.acquire() as conn:
        revision = await conn.fetchval(
            """
            INSERT INTO user_states (user_id, state, channel_request_id, context, revision)
            VALUES ($1, $2, $3, $4::jsonb, 1)
            ON CONFLICT (user_id) DO UPDATE
                SET state = EXCLUDED.state,
                    channel_request_id = CASE WHEN EXCLUDED.state = 'idle' THEN NULL ELSE EXCLUDED.channel_request_id END,
                    context = CASE WHEN EXCLUDED.state = 'idle' THEN '{}'::jsonb ELSE EXCLUDED.context END,
                    revision = user_states.revision + 1,
                    updated_at = NOW()
            RETURNING revision
            """,
            user_id,
            state,
            channel_request_id,
            context_json,
        )
    return int(revision)


async def get_user_state(user_id: int) -> dict | None:
    pool = get_db_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT user_id, state, channel_request_id, revision, context, last_mid, last_text
            FROM user_states
            WHERE user_id = $1
            """,
            user_id,
        )
    return dict(row) if row else None


async def clear_user_state(user_id: int) -> None:
    await set_user_state(user_id, "idle")


async def save_last_mid(user_id: int, mid: str | None, text: str | None = None) -> None:
    if not mid:
        return
    pool = get_db_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO user_states (user_id, state, last_mid, last_text)
            VALUES ($1, 'idle', $2, $3)
            ON CONFLICT (user_id) DO UPDATE
                SET last_mid = EXCLUDED.last_mid,
                    last_text = EXCLUDED.last_text,
                    updated_at = NOW()
            """,
            user_id,
            mid,
            text,
        )
