import logging

from bot.transport.client import MaxClient
from config import settings

logger = logging.getLogger("max-bot.channel")


class ChannelConfigurationError(RuntimeError):
    """Channel publishing is not configured."""


class ChannelPublishError(RuntimeError):
    """MAX did not return a published message ID."""


def _request_button() -> dict:
    username = settings.MAX_BOT_USERNAME or ""
    if not username:
        raise ChannelConfigurationError("MAX_BOT_USERNAME is not configured")
    return {
        "type": "link",
        "text": "Опубликовать заявку",
        "url": f"https://max.ru/{username}?start=new_request",
    }


async def _publish_post(max_client: MaxClient, text: str, kind: str) -> str:
    if not settings.channel_configured or settings.MAX_CHANNEL_ID is None:
        raise ChannelConfigurationError("MAX_CHANNEL_ID is not configured")

    clean_text = text.strip()
    if not clean_text:
        raise ValueError("Post text is empty")

    response = await max_client.send_message(
        chat_id=settings.MAX_CHANNEL_ID,
        text=clean_text,
        buttons=[[_request_button()]],
    )
    message = response.get("message") if isinstance(response, dict) else None
    body = message.get("body") if isinstance(message, dict) else None
    mid = body.get("mid") if isinstance(body, dict) else None
    if not isinstance(mid, str) or not mid:
        raise ChannelPublishError("MAX response does not contain message.body.mid")

    logger.info("Published %s to channel %s: %s", kind, settings.MAX_CHANNEL_ID, mid)
    return mid


async def publish_admin_post(max_client: MaxClient, text: str) -> str:
    return await _publish_post(max_client, text, "admin")


async def publish_channel_request(max_client: MaxClient, text: str) -> str:
    return await _publish_post(max_client, text, "request")
