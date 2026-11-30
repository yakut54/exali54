import io
import logging

from PIL import Image

from bot.transport.client import MaxClient
from bot.ui.keyboards import admin_keyboard, back_to_home_keyboard
from config import settings
from services.channel.outbox_enqueue import enqueue_admin_publication
from services.channel.outbox_store import (
    OutboxStateError,
    QueuedPublication,
    get_publication_by_key,
    publication_result,
)
from services.channel.publisher import ChannelConfigurationError, channel_request_keyboard_for
from services.states import set_user_state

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


async def queue_admin_channel_post(
    user_id: int,
    idempotency_key: str,
    text: str,
    image_urls: list[str],
    max_client: MaxClient,
    expected_revision: int | None = None,
) -> QueuedPublication:
    if not settings.channel_configured or settings.MAX_CHANNEL_ID is None:
        raise ChannelConfigurationError("MAX_CHANNEL_ID is not configured")
    existing = await get_publication_by_key(idempotency_key)
    if existing:
        result = publication_result(existing)
        assert result is not None
        return result

    buttons = channel_request_keyboard_for(max_client)
    attachments: list[dict] = []
    for index, url in enumerate(image_urls, start=1):
        image_bytes = await max_client.download_file(url)
        payload = await max_client.upload_image(image_bytes, _image_filename(image_bytes, index))
        attachments.append({"type": "image", "payload": payload})

    try:
        return await enqueue_admin_publication(
            idempotency_key=idempotency_key,
            admin_user_id=user_id,
            channel_chat_id=settings.MAX_CHANNEL_ID,
            text=text,
            attachments=attachments,
            buttons=buttons,
            expected_revision=expected_revision,
        )
    except OutboxStateError as exc:
        raise StaleStateError from exc


async def admin_callback(user_id: int, data: str) -> tuple[str, list[list[dict]]]:
    if data == "admin:channel_post":
        await set_user_state(user_id, "wait_channel_admin_post")
        return (
            "Пришли пост для канала.\nМожно отправить текст, фото или текст с фото.",
            back_to_home_keyboard(),
        )
    return admin_panel_text(), admin_keyboard()
