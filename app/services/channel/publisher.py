import logging
from dataclasses import dataclass

from bot.transport.client import MaxClient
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


def _request_keyboard(max_client: MaxClient) -> list[list[dict]]:
    username = max_client.bot_username or settings.MAX_BOT_USERNAME or ""
    if not username:
        raise ChannelConfigurationError("MAX_BOT_USERNAME is not configured")
    return channel_request_keyboard(username)


async def _publish_post(
    max_client: MaxClient,
    text: str,
    kind: str,
    attachments: list[dict] | None = None,
) -> PublishedChannelPost:
    if not settings.channel_configured or settings.MAX_CHANNEL_ID is None:
        raise ChannelConfigurationError("MAX_CHANNEL_ID is not configured")

    clean_text = text.strip()
    if not clean_text and not attachments:
        raise ValueError("Post must contain text or attachments")

    response = await max_client.send_message(
        chat_id=settings.MAX_CHANNEL_ID,
        text=clean_text,
        buttons=_request_keyboard(max_client),
        attachments=attachments,
    )
    message = response.get("message") if isinstance(response, dict) else None
    body = message.get("body") if isinstance(message, dict) else None
    mid = body.get("mid") if isinstance(body, dict) else None
    if not isinstance(mid, str) or not mid:
        raise ChannelPublishError("MAX response does not contain message.body.mid")
    url = message.get("url") if isinstance(message, dict) and isinstance(message.get("url"), str) else None

    logger.info("Published %s to channel %s: %s", kind, settings.MAX_CHANNEL_ID, mid)
    return PublishedChannelPost(mid=mid, url=url)


async def publish_admin_post(
    max_client: MaxClient,
    text: str,
    attachments: list[dict] | None = None,
) -> PublishedChannelPost:
    return await _publish_post(max_client, text, "admin", attachments)


async def publish_channel_request(max_client: MaxClient, text: str) -> PublishedChannelPost:
    return await _publish_post(max_client, text, "request")
