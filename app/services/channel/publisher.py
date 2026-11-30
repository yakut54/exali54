import logging
from dataclasses import dataclass

from bot.transport.client import MaxClient
from bot.transport.errors import MaxApiError
from bot.ui.keyboards import channel_request_keyboard
from config import settings

logger = logging.getLogger("max-bot.channel")


class ChannelConfigurationError(RuntimeError):
    """Channel publishing is not configured."""


class ChannelPublishError(RuntimeError):
    """MAX did not return a published message ID."""


@dataclass(frozen=True)
class PublishedChannelPost:
    mid: str
    url: str | None


def channel_request_keyboard_for(max_client: MaxClient) -> list[list[dict]]:
    username = max_client.bot_username or settings.MAX_BOT_USERNAME or ""
    if not username:
        raise ChannelConfigurationError("MAX_BOT_USERNAME is not configured")
    return channel_request_keyboard(username)


async def send_claimed_publication(
    max_client: MaxClient,
    *,
    kind: str,
    channel_chat_id: int,
    text: str,
    attachments: list[dict],
    buttons: list[list[dict]],
) -> PublishedChannelPost:
    clean_text = text.strip()
    if not clean_text and not attachments:
        raise ValueError("Post must contain text or attachments")

    response = await max_client.send_message(
        chat_id=channel_chat_id,
        text=clean_text,
        buttons=buttons,
        attachments=attachments,
    )
    message = response.get("message") if isinstance(response, dict) else None
    body = message.get("body") if isinstance(message, dict) else None
    mid = body.get("mid") if isinstance(body, dict) else None
    if not isinstance(mid, str) or not mid:
        raise ChannelPublishError("MAX response does not contain message.body.mid")
    url = message.get("url") if isinstance(message, dict) and isinstance(message.get("url"), str) else None

    logger.info("Published %s to channel %s: %s", kind, channel_chat_id, mid)
    return PublishedChannelPost(mid=mid, url=url)


async def edit_claimed_publication(
    max_client: MaxClient,
    *,
    target_mid: str,
    text: str,
    attachments: list[dict],
    buttons: list[list[dict]],
) -> PublishedChannelPost:
    result = await max_client.edit_publication(target_mid, text, buttons, attachments)
    if not result:
        raise ChannelPublishError("MAX rejected the publication edit")
    return PublishedChannelPost(mid=target_mid, url=None)


async def delete_claimed_publication(max_client: MaxClient, *, target_mid: str) -> PublishedChannelPost:
    try:
        await max_client.delete_message(target_mid)
    except MaxApiError as exc:
        if exc.status_code != 404 and exc.code not in {"not.found", "message.not.found"}:
            raise
    return PublishedChannelPost(mid=target_mid, url=None)
