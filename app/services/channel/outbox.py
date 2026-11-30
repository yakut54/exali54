import logging
import time
from uuid import uuid4

import httpx

from bot.transport.client import MaxClient
from bot.transport.errors import MaxApiError
from logging_safe import safe_error
from observability import PUBLICATION_ATTEMPTS, PUBLICATION_LATENCY
from services.channel.outbox_completion import complete_publication
from services.channel.outbox_notifications import notify_publication
from services.channel.outbox_store import claim_next_publication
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
        return min(max(1, retry_after), 3600)
    return min(30 * item["attempts"], 300)


async def _safe_defer(
    max_client: MaxClient,
    item: dict,
    lease_token: str,
    exc: Exception,
    retry_after: int | None = None,
) -> None:
    if item["attempts"] >= _MAX_SAFE_ATTEMPTS:
        if await fail_publication(item["id"], lease_token, error=safe_error(exc)):
            PUBLICATION_ATTEMPTS.labels(item["kind"], "failed").inc()
            await notify_publication(max_client, item, "failed")
        return
    if await defer_publication(
        item["id"],
        lease_token,
        error=safe_error(exc),
        retry_delay_seconds=_retry_delay(item, retry_after),
    ):
        PUBLICATION_ATTEMPTS.labels(item["kind"], "deferred").inc()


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
        if await fail_publication(item["id"], lease_token, error=safe_error(exc)):
            PUBLICATION_ATTEMPTS.labels(item["kind"], "failed").inc()
            await notify_publication(max_client, item, "failed")
    except MaxApiError as exc:
        if exc.retryable:
            await _safe_defer(max_client, item, lease_token, exc, exc.retry_after)
        elif exc.ambiguous:
            if await mark_publication_uncertain(item["id"], lease_token, error=safe_error(exc)):
                PUBLICATION_ATTEMPTS.labels(item["kind"], "uncertain").inc()
                await notify_publication(max_client, item, "uncertain")
        elif await fail_publication(item["id"], lease_token, error=safe_error(exc)):
            PUBLICATION_ATTEMPTS.labels(item["kind"], "failed").inc()
            await notify_publication(max_client, item, "failed")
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
        if await mark_publication_uncertain(item["id"], lease_token, error=safe_error(exc)):
            await notify_publication(max_client, item, "uncertain")
    except Exception as exc:
        logger.exception("Ambiguous publication failure for outbox %s", item["id"])
        if await mark_publication_uncertain(item["id"], lease_token, error=safe_error(exc)):
            await notify_publication(max_client, item, "uncertain")
    else:
        try:
            completed = await complete_publication(item["id"], lease_token, published)
        except Exception as exc:
            logger.exception("Failed to save published outbox item %s", item["id"])
            await mark_publication_uncertain(item["id"], lease_token, error=safe_error(exc))
            await notify_publication(max_client, item, "uncertain")
        else:
            if completed:
                PUBLICATION_ATTEMPTS.labels(item["kind"], "sent").inc()
                PUBLICATION_LATENCY.labels(item["kind"]).observe(
                    max(0.0, time.time() - item["created_at"].timestamp())
                )
                await notify_publication(max_client, item, "sent", published.url)
    return True
