import logging
from uuid import uuid4

import httpx

from bot.transport.client import MaxClient
from bot.transport.errors import MaxApiError
from services.channel.outbox_completion import complete_publication
from services.channel.outbox_store import (
    claim_next_publication,
    mark_publication_notified,
)
from services.channel.outbox_transitions import (
    defer_publication,
    fail_publication,
    mark_publication_uncertain,
)
from services.channel.publisher import (
    ChannelConfigurationError,
    ChannelPublishError,
    send_claimed_publication,
)

logger = logging.getLogger("max-bot.channel.outbox")
_MAX_SAFE_ATTEMPTS = 5


def _retry_delay(item: dict, retry_after: int | None = None) -> int:
    if retry_after is not None:
        return max(1, retry_after)
    return min(30 * item["attempts"], 300)


async def _notify(max_client: MaxClient, item: dict, status: str, url: str | None = None) -> None:
    user_id = item.get("notify_user_id")
    if not user_id or item.get("notified_at"):
        return
    if status == "sent":
        text = "✅ Пост опубликован в канале." + (f"\n{url}" if url else "")
    elif status == "uncertain":
        text = "⚠️ Результат публикации неопределён. Повторно не отправляй — админ проверит канал."
    else:
        text = "⚠️ Не удалось опубликовать пост. Отправь заявку заново или проверь логи сервера."
    try:
        await max_client.send_message(chat_id=None, text=text, user_id=int(user_id))
    except Exception:
        logger.exception("Failed to notify user %s about publication %s", user_id, item["id"])
        return
    await mark_publication_notified(item["id"])


async def _safe_defer(
    max_client: MaxClient,
    item: dict,
    lease_token: str,
    exc: Exception,
    retry_after: int | None = None,
) -> None:
    if item["attempts"] >= _MAX_SAFE_ATTEMPTS:
        if await fail_publication(item["id"], lease_token, error=str(exc)):
            await _notify(max_client, item, "failed")
        return
    await defer_publication(
        item["id"],
        lease_token,
        error=str(exc),
        retry_delay_seconds=_retry_delay(item, retry_after),
    )


async def process_next_publication(max_client: MaxClient) -> bool:
    lease_token = uuid4().hex
    item = await claim_next_publication(lease_token)
    if item is None:
        return False

    try:
        payload = item["payload"]
        if not isinstance(payload, dict):
            raise ValueError("Publication payload must be an object")
        text = payload.get("text")
        attachments = payload.get("attachments")
        buttons = payload.get("buttons")
        if not isinstance(text, str) or not isinstance(attachments, list) or not isinstance(buttons, list):
            raise ValueError("Publication payload has invalid fields")
        published = await send_claimed_publication(
            max_client,
            kind=item["kind"],
            channel_chat_id=item["channel_chat_id"],
            text=text,
            attachments=attachments,
            buttons=buttons,
        )
    except (ChannelConfigurationError, ValueError) as exc:
        if await fail_publication(item["id"], lease_token, error=str(exc)):
            await _notify(max_client, item, "failed")
    except MaxApiError as exc:
        if exc.retryable:
            await _safe_defer(max_client, item, lease_token, exc, exc.retry_after)
        elif exc.ambiguous:
            if await mark_publication_uncertain(item["id"], lease_token, error=str(exc)):
                await _notify(max_client, item, "uncertain")
        elif await fail_publication(item["id"], lease_token, error=str(exc)):
            await _notify(max_client, item, "failed")
    except (httpx.ConnectTimeout, httpx.ConnectError, httpx.PoolTimeout) as exc:
        await _safe_defer(max_client, item, lease_token, exc)
    except (
        httpx.ReadTimeout,
        httpx.ReadError,
        httpx.WriteTimeout,
        httpx.WriteError,
        httpx.RemoteProtocolError,
        ChannelPublishError,
    ) as exc:
        if await mark_publication_uncertain(item["id"], lease_token, error=str(exc)):
            await _notify(max_client, item, "uncertain")
    except Exception as exc:
        logger.exception("Ambiguous publication failure for outbox %s", item["id"])
        if await mark_publication_uncertain(item["id"], lease_token, error=str(exc)):
            await _notify(max_client, item, "uncertain")
    else:
        try:
            completed = await complete_publication(item["id"], lease_token, published)
        except Exception as exc:
            logger.exception("Failed to save published outbox item %s", item["id"])
            await mark_publication_uncertain(item["id"], lease_token, error=str(exc))
            await _notify(max_client, item, "uncertain")
        else:
            if completed:
                await _notify(max_client, item, "sent", published.url)
    return True
