import hashlib

from bot.transport.client import MaxClient
from config import settings
from db import get_db_pool
from services.media import MediaValidationError, prepare_image, validate_image_urls


async def stage_request_media(
    request_id: int,
    image_urls: list[str],
    message_mid: str,
    max_client: MaxClient,
) -> list[dict]:
    validate_image_urls(image_urls)
    payloads: list[dict] = []
    returned_ids: set[int] = set()
    for index, url in enumerate(image_urls, start=1):
        image_bytes = await max_client.download_file(url)
        normalized, filename = await prepare_image(image_bytes, index)
        digest = hashlib.sha256(normalized).hexdigest()
        source_key = f"{message_mid}:{index}"
        async with get_db_pool().acquire() as conn, conn.transaction():
            await conn.execute("SELECT 1 FROM channel_requests WHERE id = $1 FOR UPDATE", request_id)
            row = await conn.fetchrow(
                "SELECT * FROM channel_request_attachments WHERE request_id = $1 AND source_key = $2",
                request_id,
                source_key,
            )
            if row is not None and row["sha256"] != digest:
                raise MediaValidationError("Image source changed on retry")
            if row is None:
                row = await conn.fetchrow(
                    """
                    SELECT * FROM channel_request_attachments
                    WHERE request_id = $1 AND sha256 = $2 AND data IS NOT NULL
                    ORDER BY id LIMIT 1
                    """,
                    request_id,
                    digest,
                )
            if row is None:
                stats = await conn.fetchrow(
                    """
                    SELECT COUNT(*) AS count, COALESCE(SUM(size_bytes), 0) AS total_bytes
                    FROM channel_request_attachments
                    WHERE request_id = $1 AND data IS NOT NULL
                    """,
                    request_id,
                )
                if stats["count"] >= settings.MAX_ATTACHMENTS:
                    raise MediaValidationError("Too many images")
                if stats["total_bytes"] + len(normalized) > settings.MEDIA_MAX_TOTAL_BYTES:
                    raise MediaValidationError("Total image size is too large")
                row = await conn.fetchrow(
                    """
                    INSERT INTO channel_request_attachments (
                        request_id, source_key, sha256, mime_type, size_bytes, data, status
                    ) VALUES ($1, $2, $3, 'image/jpeg', $4, $5, 'stored')
                    RETURNING *
                    """,
                    request_id,
                    source_key,
                    digest,
                    len(normalized),
                    normalized,
                )
            if row is None:
                raise MediaValidationError("Image was not stored")
            stored_row = dict(row)
            duplicate = stored_row["id"] in returned_ids
            returned_ids.add(stored_row["id"])
        if duplicate:
            continue
        payload = stored_row["max_payload"]
        if payload is None:
            payload = await max_client.upload_image(normalized, filename)
            async with get_db_pool().acquire() as conn:
                await conn.execute(
                    """
                    UPDATE channel_request_attachments
                    SET max_payload = $2::jsonb, status = 'uploaded', updated_at = NOW()
                    WHERE id = $1
                    """,
                    stored_row["id"],
                    payload,
                )
        payloads.append({"type": "image", "payload": payload})
    return payloads
