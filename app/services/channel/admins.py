import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta

from bot.transport.client import MaxClient
from config import settings
from db import get_db_pool
from logging_safe import safe_error

logger = logging.getLogger("max-bot.channel.admins")
_sync_lock = asyncio.Lock()


def is_bot_admin(user_id: int) -> bool:
    return user_id == settings.ADMIN_USER_ID


async def _sync_is_fresh(conn, chat_id: int, now: datetime) -> bool:
    row = await conn.fetchrow(
        "SELECT last_success_at FROM channel_admin_sync WHERE channel_chat_id = $1",
        chat_id,
    )
    if not row or row["last_success_at"] is None:
        return False
    return now - row["last_success_at"] < timedelta(seconds=settings.CHANNEL_ADMIN_CACHE_TTL)


async def refresh_channel_admins(max_client: MaxClient, force: bool = False) -> bool:
    if not settings.channel_configured or settings.MAX_CHANNEL_ID is None:
        return False
    chat_id = settings.MAX_CHANNEL_ID

    async with _sync_lock:
        now = datetime.now(UTC)
        if not force:
            async with get_db_pool().acquire() as conn:
                if await _sync_is_fresh(conn, chat_id, now):
                    return True

        try:
            admins = await max_client.get_channel_admins(chat_id)
        except Exception as exc:
            async with get_db_pool().acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO channel_admin_sync (channel_chat_id, last_error_at, last_error)
                    VALUES ($1, $2, $3)
                    ON CONFLICT (channel_chat_id) DO UPDATE
                        SET last_error_at = EXCLUDED.last_error_at,
                            last_error = EXCLUDED.last_error
                    """,
                    chat_id,
                    datetime.now(UTC),
                    safe_error(exc)[:1000],
                )
            logger.warning("Failed to refresh channel admins for %s: %s", chat_id, safe_error(exc))
            return False

        checked_at = datetime.now(UTC)
        expires_at = checked_at + timedelta(seconds=settings.CHANNEL_ADMIN_CACHE_TTL)
        rows = []
        for admin in admins:
            user_id = admin.get("user_id")
            if not isinstance(user_id, int):
                continue
            permissions = admin.get("permissions")
            if not isinstance(permissions, list):
                permissions = []
            rows.append((chat_id, user_id, json.dumps(permissions, ensure_ascii=False)))

        async with get_db_pool().acquire() as conn, conn.transaction():
            await conn.execute("DELETE FROM channel_admins WHERE channel_chat_id = $1", chat_id)
            if rows:
                await conn.executemany(
                    """
                        INSERT INTO channel_admins (
                            channel_chat_id, user_id, is_admin, permissions, checked_at, expires_at
                        )
                        VALUES ($1, $2, TRUE, $3::jsonb, $4, $5)
                        """,
                    [
                        (channel_id, admin_user_id, admin_permissions, checked_at, expires_at)
                        for channel_id, admin_user_id, admin_permissions in rows
                    ],
                )
            await conn.execute(
                """
                    INSERT INTO channel_admin_sync (channel_chat_id, last_success_at, last_error_at, last_error)
                    VALUES ($1, $2, NULL, NULL)
                    ON CONFLICT (channel_chat_id) DO UPDATE
                        SET last_success_at = EXCLUDED.last_success_at,
                            last_error_at = NULL,
                            last_error = NULL
                    """,
                chat_id,
                checked_at,
            )
        logger.info("Refreshed %s channel admins for %s", len(rows), chat_id)
        return True


async def is_channel_admin(user_id: int, max_client: MaxClient) -> bool:
    if is_bot_admin(user_id):
        return True
    if not settings.channel_configured or settings.MAX_CHANNEL_ID is None:
        return False
    try:
        if not await refresh_channel_admins(max_client):
            return False
        async with get_db_pool().acquire() as conn:
            value = await conn.fetchval(
                """
                SELECT is_admin
                FROM channel_admins
                WHERE channel_chat_id = $1 AND user_id = $2 AND expires_at > NOW()
                """,
                settings.MAX_CHANNEL_ID,
                user_id,
            )
        return bool(value)
    except Exception:
        logger.exception("Channel admin check failed for user %s", user_id)
        return False


async def can_publish_channel_posts(user_id: int, max_client: MaxClient) -> bool:
    return await is_channel_admin(user_id, max_client)


async def bot_channel_permissions(max_client: MaxClient) -> set[str]:
    if not settings.channel_configured or settings.MAX_CHANNEL_ID is None:
        return set()
    try:
        if max_client.bot_user_id is None:
            await max_client.get_me()
        if max_client.bot_user_id is None or not await refresh_channel_admins(max_client):
            return set()
        async with get_db_pool().acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT permissions FROM channel_admins
                WHERE channel_chat_id = $1 AND user_id = $2 AND expires_at > NOW()
                """,
                settings.MAX_CHANNEL_ID,
                max_client.bot_user_id,
            )
        if row is None or not isinstance(row["permissions"], list):
            return set()
        permissions = {item for item in row["permissions"] if isinstance(item, str)}
        if "edit_message" in permissions:
            permissions.add("edit")
        if "delete_message" in permissions:
            permissions.add("delete")
        return permissions
    except Exception:
        logger.exception("Bot channel permission check failed")
        return set()


async def can_bot_edit_channel_posts(max_client: MaxClient) -> bool:
    return "edit" in await bot_channel_permissions(max_client)


async def can_bot_delete_channel_posts(max_client: MaxClient) -> bool:
    return "delete" in await bot_channel_permissions(max_client)
