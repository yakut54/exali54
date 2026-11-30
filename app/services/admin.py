import io
import json
import logging

from PIL import Image

from bot.transport.client import MaxClient
from bot.ui.keyboards import admin_keyboard, back_to_home_keyboard
from config import settings
from db import get_db_pool

from services.channel.publisher import publish_admin_post
from services.states import clear_user_state, get_user_state, set_user_state

logger = logging.getLogger("max-bot.admin")


class StaleStateError(RuntimeError):
    """Admin dialog changed while the post was being prepared."""


def admin_panel_text() -> str:
    return "🛠 **Админка бота**\n\nДоступна публикация постов в канал."


def channel_admin_panel_text() -> str:
    return "🛠 **Админка канала**\n\nДоступна только публикация постов в канал."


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
    expected_revision: int | None = None,
) -> tuple[str, str | None]:
    attachments: list[dict] = []
    for index, url in enumerate(image_urls, start=1):
        image_bytes = await max_client.download_file(url)
        payload = await max_client.upload_image(image_bytes, _image_filename(image_bytes, index))
        attachments.append({"type": "image", "payload": payload})

    if expected_revision is not None:
        state = await get_user_state(user_id)
        if state is None or state.get("revision") != expected_revision:
            raise StaleStateError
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
    if data == "admin:channel_post":
        await set_user_state(user_id, "wait_channel_admin_post")
        return (
            "Пришли пост для канала.\nМожно отправить текст, фото или текст с фото.",
            back_to_home_keyboard(),
        )
    return admin_panel_text(), admin_keyboard()
