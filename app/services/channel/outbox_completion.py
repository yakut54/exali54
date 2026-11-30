from db import get_db_pool
from services.channel.publisher import PublishedChannelPost


async def _finalize(conn, row: dict, published: PublishedChannelPost) -> None:
    payload = row["payload"]
    attachments = payload.get("attachments", [])
    post_id = await conn.fetchval(
        """
        INSERT INTO channel_posts (
            kind, request_id, admin_user_id, channel_chat_id,
            channel_mid, url, text, attachments
        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb)
        ON CONFLICT (channel_chat_id, channel_mid) DO NOTHING RETURNING id
        """,
        row["kind"],
        row["request_id"],
        row["admin_user_id"],
        row["channel_chat_id"],
        published.mid,
        published.url,
        payload["text"],
        attachments,
    )
    if post_id is None:
        post_id = await conn.fetchval(
            "SELECT id FROM channel_posts WHERE channel_chat_id = $1 AND channel_mid = $2",
            row["channel_chat_id"],
            published.mid,
        )
    await conn.execute(
        """
        UPDATE channel_publication_outbox
        SET status = 'sent', channel_mid = $2, url = $3, channel_post_id = $4,
            sent_at = NOW(), updated_at = NOW(), locked_at = NULL, locked_by = NULL
        WHERE id = $1
        """,
        row["id"],
        published.mid,
        published.url,
        post_id,
    )
    if row["request_id"]:
        await conn.execute(
            """
            UPDATE channel_requests
            SET status = 'published', channel_chat_id = $2, channel_mid = $3,
                url = $4, published_at = NOW(), updated_at = NOW()
            WHERE id = $1
            """,
            row["request_id"],
            row["channel_chat_id"],
            published.mid,
            published.url,
        )


async def complete_publication(
    outbox_id: int,
    lease_token: str,
    published: PublishedChannelPost,
) -> bool:
    async with get_db_pool().acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            """
                SELECT * FROM channel_publication_outbox
                WHERE id = $1 AND status IN ('sending', 'uncertain') AND locked_by = $2
                FOR UPDATE
                """,
            outbox_id,
            lease_token,
        )
        if row is None:
            return False
        await _finalize(conn, dict(row), published)
    return True


async def resolve_uncertain_sent(outbox_id: int, published: PublishedChannelPost) -> bool:
    async with get_db_pool().acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            "SELECT * FROM channel_publication_outbox WHERE id = $1 AND status = 'uncertain' FOR UPDATE",
            outbox_id,
        )
        if row is None:
            return False
        await _finalize(conn, dict(row), published)
    return True
