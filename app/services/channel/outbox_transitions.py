from db import get_db_pool
from services.channel.request_delete_store import mark_request_deleted


async def _fail_request(conn, outbox_id: int) -> None:
    await conn.execute(
        """
        UPDATE channel_requests SET status = 'failed', updated_at = NOW()
        WHERE id = (
            SELECT request_id FROM channel_publication_outbox WHERE id = $1 AND operation = 'publish'
        )
        """,
        outbox_id,
    )


async def defer_publication(
    outbox_id: int,
    lease_token: str,
    *,
    error: str,
    retry_delay_seconds: int,
) -> bool:
    async with get_db_pool().acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            """
                UPDATE channel_publication_outbox
                SET status = CASE WHEN attempts >= 5 THEN 'failed' ELSE 'pending' END,
                    available_at = CASE WHEN attempts >= 5 THEN NOW()
                        ELSE NOW() + make_interval(secs => $3) END,
                    locked_at = NULL, locked_by = NULL, updated_at = NOW(), last_error = $4
                WHERE id = $1 AND status = 'sending' AND locked_by = $2
                RETURNING *
            """,
            outbox_id,
            lease_token,
            retry_delay_seconds,
            error[:2000],
        )
        if row and row["status"] == "failed":
            await _fail_request(conn, outbox_id)
    return row is not None


async def fail_publication(outbox_id: int, lease_token: str, *, error: str) -> bool:
    async with get_db_pool().acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            """
                UPDATE channel_publication_outbox
                SET status = 'failed', locked_at = NULL, locked_by = NULL,
                    updated_at = NOW(), last_error = $3
                WHERE id = $1 AND status = 'sending' AND locked_by = $2
                RETURNING id
            """,
            outbox_id,
            lease_token,
            error[:2000],
        )
        if row:
            await _fail_request(conn, outbox_id)
    return row is not None


async def mark_publication_uncertain(outbox_id: int, lease_token: str, *, error: str) -> bool:
    async with get_db_pool().acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE channel_publication_outbox
            SET status = 'uncertain', updated_at = NOW(), last_error = $3
            WHERE id = $1 AND status IN ('sending', 'uncertain') AND locked_by = $2
            RETURNING id
            """,
            outbox_id,
            lease_token,
            error[:2000],
        )
    return row is not None


async def retry_failed_publication(outbox_id: int) -> bool:
    async with get_db_pool().acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            """
                UPDATE channel_publication_outbox
                SET status = 'pending', available_at = NOW(), locked_at = NULL,
                    locked_by = NULL, last_error = NULL, updated_at = NOW()
                WHERE id = $1 AND status = 'failed' RETURNING request_id, operation
            """,
            outbox_id,
        )
        if row and row["request_id"] and row["operation"] == "publish":
            await conn.execute(
                "UPDATE channel_requests SET status = 'publishing', updated_at = NOW() WHERE id = $1",
                row["request_id"],
            )
    return row is not None


async def mark_uncertain_absent(outbox_id: int) -> bool:
    async with get_db_pool().acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            "SELECT * FROM channel_publication_outbox WHERE id = $1 AND status = 'uncertain' FOR UPDATE",
            outbox_id,
        )
        if row is None:
            return False
        if row["operation"] in {"edit", "delete"}:
            await mark_request_deleted(row["request_id"], row["notify_user_id"], conn)
            await conn.execute(
                """
                UPDATE channel_publication_outbox
                SET status = 'sent', sent_at = NOW(), updated_at = NOW(),
                    last_error = 'operator confirmed target is absent'
                WHERE id = $1
                """,
                outbox_id,
            )
        else:
            await conn.execute(
                """
                UPDATE channel_publication_outbox
                SET status = 'failed', updated_at = NOW(),
                    last_error = 'operator confirmed publication is absent'
                WHERE id = $1
                """,
                outbox_id,
            )
            await _fail_request(conn, outbox_id)
    return True
