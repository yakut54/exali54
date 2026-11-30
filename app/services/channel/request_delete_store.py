from db import get_db_pool


async def _mark_request_deleted(conn, request_id: int, user_id: int) -> bool:
    updated = await conn.fetchval(
        """
        UPDATE channel_requests SET status = 'deleted', deleted_at = NOW(),
            pending_edit = NULL, updated_at = NOW()
        WHERE id = $1 AND user_id = $2 AND status = 'published' RETURNING id
        """,
        request_id,
        user_id,
    )
    if updated is None:
        return False
    await conn.execute(
        "UPDATE channel_posts SET deleted_at = NOW(), updated_at = NOW() WHERE request_id = $1",
        request_id,
    )
    return True


async def mark_request_deleted(request_id: int, user_id: int, conn=None) -> bool:
    if conn is not None:
        return await _mark_request_deleted(conn, request_id, user_id)
    async with get_db_pool().acquire() as own_conn, own_conn.transaction():
        return await _mark_request_deleted(own_conn, request_id, user_id)
