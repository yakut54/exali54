from db import get_db_pool
from services.channel.publisher import PublishedChannelPost
from services.channel.request_delete_store import mark_request_deleted
from services.channel.request_management_store import apply_pending_edit


async def _publish(conn, row: dict, published: PublishedChannelPost) -> None:
    payload = row["payload"]
    post_id = await conn.fetchval(
        """
        INSERT INTO channel_posts (
            kind, request_id, admin_user_id, channel_chat_id,
            channel_mid, url, text, attachments, request_version
        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9)
        ON CONFLICT (channel_chat_id, channel_mid) DO NOTHING RETURNING id
        """,
        row["kind"],
        row["request_id"],
        row["admin_user_id"],
        row["channel_chat_id"],
        published.mid,
        published.url,
        payload["text"],
        payload.get("attachments", []),
        row["request_version"],
    )
    if post_id is None:
        post_id = await conn.fetchval(
            "SELECT id FROM channel_posts WHERE channel_chat_id = $1 AND channel_mid = $2",
            row["channel_chat_id"],
            published.mid,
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
    await _mark_sent(conn, row, published, post_id)


async def _edit(conn, row: dict, published: PublishedChannelPost) -> bool:
    payload = row["payload"]
    revision = payload.get("pending_revision")
    if not isinstance(revision, int):
        return False
    applied = await apply_pending_edit(row["request_id"], row["notify_user_id"], revision, conn)
    if not applied:
        return False
    post_id = await conn.fetchval(
        "SELECT id FROM channel_posts WHERE request_id = $1 ORDER BY id DESC LIMIT 1",
        row["request_id"],
    )
    await _mark_sent(conn, row, published, post_id)
    return True


async def _delete(conn, row: dict, published: PublishedChannelPost) -> bool:
    deleted = await mark_request_deleted(row["request_id"], row["notify_user_id"], conn)
    if not deleted:
        return False
    post_id = await conn.fetchval(
        "SELECT id FROM channel_posts WHERE request_id = $1 ORDER BY id DESC LIMIT 1",
        row["request_id"],
    )
    await _mark_sent(conn, row, published, post_id)
    return True


async def _mark_sent(conn, row: dict, published: PublishedChannelPost, post_id: int | None) -> None:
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
        row = dict(row)
        if row["operation"] == "edit":
            return await _edit(conn, row, published)
        if row["operation"] == "delete":
            return await _delete(conn, row, published)
        await _publish(conn, row, published)
    return True


async def resolve_uncertain_sent(outbox_id: int, published: PublishedChannelPost) -> bool:
    async with get_db_pool().acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            "SELECT * FROM channel_publication_outbox WHERE id = $1 AND status = 'uncertain' FOR UPDATE",
            outbox_id,
        )
        if row is None:
            return False
        row = dict(row)
        if row["operation"] != "publish":
            return False
        await _publish(conn, row, published)
    return True
