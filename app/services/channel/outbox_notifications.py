import logging

from bot.transport.client import MaxClient
from bot.ui.keyboards import publication_result_keyboard
from services.channel.admins import is_bot_admin, is_channel_admin
from services.channel.outbox_store import list_unnotified_publications, mark_publication_notified

logger = logging.getLogger("max-bot.channel.outbox.notifications")


def _message(status: str, url: str | None) -> str:
    if status == "sent":
        return "✅ Пост опубликован в канале." + (f"\n{url}" if url else "")
    if status == "uncertain":
        return "⚠️ Результат публикации неопределён. Повторно не отправляй — админ проверит канал."
    return "⚠️ Не удалось опубликовать пост. Отправь заявку заново или проверь логи сервера."


async def _fallback(max_client: MaxClient, item: dict, text: str, buttons: list[list[dict]]) -> None:
    user_id = int(item["notify_user_id"])
    try:
        await max_client.send_message(chat_id=None, text=text, buttons=buttons, user_id=user_id)
    except Exception:
        logger.exception("Failed to notify user %s about publication %s", user_id, item["id"])
        return
    notify_mid = item.get("notify_mid")
    if notify_mid:
        try:
            await max_client.edit_message(notify_mid, item.get("notify_text") or text, buttons=[])
        except Exception:
            logger.exception("Failed to clear stale buttons for publication %s", item["id"])
    await mark_publication_notified(item["id"])


async def notify_publication(
    max_client: MaxClient,
    item: dict,
    status: str,
    url: str | None = None,
    *,
    allow_fallback: bool = False,
) -> None:
    user_id = item.get("notify_user_id")
    if not user_id or item.get("notified_at"):
        return
    text = _message(status, url)
    notify_mid = item.get("notify_mid")
    user_id_int = int(user_id)
    try:
        can_admin = is_bot_admin(user_id_int) or await is_channel_admin(user_id_int, max_client)
    except Exception:
        can_admin = False
    buttons = publication_result_keyboard(is_bot_admin=is_bot_admin(user_id_int), can_admin=can_admin)
    if notify_mid:
        try:
            edited = await max_client.edit_message(notify_mid, text, buttons=buttons)
        except Exception:
            logger.exception("Failed to edit publication status for outbox %s", item["id"])
        else:
            if edited:
                await mark_publication_notified(item["id"])
                return
        await _fallback(max_client, item, text, buttons)
        return
    if allow_fallback:
        await _fallback(max_client, item, text, buttons)


async def process_pending_notifications(max_client: MaxClient) -> int:
    processed = 0
    for item in await list_unnotified_publications():
        try:
            await notify_publication(
                max_client,
                item,
                item["status"],
                item.get("url"),
                allow_fallback=True,
            )
        except Exception:
            logger.exception("Notification iteration failed for outbox %s", item["id"])
        processed += 1
    return processed
