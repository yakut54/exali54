import asyncio
import io
import json
import logging

from PIL import Image

from bot.transport.client import MaxClient
from bot.ui.keyboards import admin_keyboard, back_to_home_keyboard
from config import settings
from db import get_db_pool

from services.channel.publisher import publish_admin_post
from services.orders import clear_user_state, set_user_state
from services.users import get_all_user_ids, is_free_beta_mode, toggle_free_beta_mode

logger = logging.getLogger("max-bot.admin")


def admin_panel_text(free_beta: bool) -> str:
    mode = "🟢 **Бесплатная бета**" if free_beta else "💳 **Платный режим**"
    return f"🛠 **Панель управления**\nРежим: {mode}\n\nВыбери действие:"


def channel_admin_panel_text() -> str:
    return "🛠 **Админка канала**\n\nДоступна только публикация постов в канал."


async def get_admin_stats() -> str:
    pool = get_db_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT
                (SELECT COUNT(*) FROM users) AS users_total,
                (SELECT COUNT(*) FROM users WHERE created_at >= NOW() - INTERVAL '24 hours') AS users_new,
                (SELECT COUNT(*) FROM orders WHERE created_at >= NOW() - INTERVAL '24 hours') AS calc_day,
                (SELECT COUNT(*) FROM orders) AS calc_total,
                (SELECT COUNT(*) FROM inn_cache) AS inn_cached,
                (SELECT COUNT(*) FROM shipments WHERE status = 'completed') AS ttn_done
            """
        )
    return (
        "📊 **Сводка**\n"
        f"👥 Пользователи: {row['users_total']} · новых за 24 ч: {row['users_new']}\n"
        f"🧮 Расчёты: {row['calc_day']} за 24 ч · всего: {row['calc_total']}\n"
        f"🛡 Записей ИНН в кэше: {row['inn_cached']}\n"
        f"📄 Завершённых ТТН: {row['ttn_done']}"
    )


async def get_recent_failures(limit: int = 7) -> str:
    pool = get_db_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT created_at, user_id, raw_text FROM parse_failures ORDER BY id DESC LIMIT $1",
            limit,
        )
    if not rows:
        return "✅ Нераспознанных запросов нет."
    lines = ["⚠️ **Последние нераспознанные заявки**"]
    for r in rows:
        text = " ".join((r["raw_text"] or "").split())[:120]
        lines.append(f"• {r['created_at']:%d.%m %H:%M} · `{r['user_id']}` — {text}")
    return "\n".join(lines)


async def run_broadcast(text: str, max_client: MaxClient) -> str:
    user_ids = await get_all_user_ids()
    ok = 0
    for uid in user_ids:
        try:
            await max_client.send_message(None, text, user_id=uid)
            ok += 1
        except Exception:
            pass
        await asyncio.sleep(0.05)
    return f"📢 Готово: сообщение доставлено {ok} из {len(user_ids)} пользователей."


def _image_filename(image_bytes: bytes, index: int) -> str:
    try:
        with Image.open(io.BytesIO(image_bytes)) as image:
            image_format = (image.format or "JPEG").upper()
    except Exception:
        image_format = "JPEG"
    extension = {
        "JPEG": "jpg",
        "JPG": "jpg",
        "PNG": "png",
        "GIF": "gif",
        "TIFF": "tiff",
        "BMP": "bmp",
        "HEIC": "heic",
    }.get(image_format, "jpg")
    return f"channel_{index}.{extension}"


async def publish_admin_channel_post(
    user_id: int,
    text: str,
    image_urls: list[str],
    max_client: MaxClient,
) -> tuple[str, str | None]:
    attachments: list[dict] = []
    for index, url in enumerate(image_urls, start=1):
        image_bytes = await max_client.download_file(url)
        payload = await max_client.upload_image(image_bytes, _image_filename(image_bytes, index))
        attachments.append({"type": "image", "payload": payload})

    published = await publish_admin_post(max_client, text, attachments=attachments)
    try:
        async with get_db_pool().acquire() as conn:
            await conn.execute(
                """
                INSERT INTO channel_posts (
                    kind, request_id, admin_user_id, channel_chat_id,
                    channel_mid, url, text, attachments
                )
                VALUES ($1, NULL, $2, $3, $4, $5, $6, $7::jsonb)
                """,
                "admin",
                user_id,
                settings.MAX_CHANNEL_ID,
                published.mid,
                published.url,
                text.strip(),
                json.dumps(attachments, ensure_ascii=False),
            )
    except Exception:
        logger.exception("Admin post %s was published but not saved", published.mid)

    await clear_user_state(user_id)
    return published.mid, published.url


async def admin_callback(user_id: int, data: str) -> tuple[str, list[list[dict]]]:
    if data == "admin:toggle_beta":
        free_beta = await toggle_free_beta_mode()
        return admin_panel_text(free_beta), admin_keyboard(free_beta)
    if data == "admin:channel_post":
        await set_user_state(user_id, "wait_channel_admin_post")
        return (
            "Пришли пост для канала.\nМожно отправить текст, фото или текст с фото.",
            back_to_home_keyboard(),
        )
    free_beta = await is_free_beta_mode()
    if data == "admin:stats":
        return await get_admin_stats(), admin_keyboard(free_beta)
    if data == "admin:fails":
        return await get_recent_failures(), admin_keyboard(free_beta)
    if data == "admin:broadcast":
        await set_user_state(user_id, "wait_broadcast")
        return "📢 **Рассылка**\nПришли текст сообщения одним сообщением:", back_to_home_keyboard()
    return admin_panel_text(free_beta), admin_keyboard(free_beta)
