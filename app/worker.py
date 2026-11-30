import asyncio
import json
import logging
from contextlib import suppress

from bot.handlers import handle_update
from bot.transport.client import MaxClient
from config import settings
from db import (
    claim_next_update,
    close_db_pool,
    complete_update,
    fail_update,
    init_db_pool,
    recover_stuck_updates,
)
from logging_safe import configure_logging, safe_error
from services.channel.outbox import process_next_publication
from services.channel.outbox_notifications import process_pending_notifications
from services.channel.outbox_store import recover_expired_publications
from worker_health import touch_heartbeat

configure_logging(
    (
        settings.max_bot_token,
        settings.webhook_secret,
        settings.deepseek_api_key,
        settings.dadata_api_key,
        settings.service_admin_token,
    )
)
logger = logging.getLogger("max-bot.worker")


async def _run_inbox_loop(client: MaxClient) -> None:
    while True:
        touch_heartbeat("inbox")
        update = await claim_next_update()
        if update is None:
            await asyncio.sleep(0.5)
            continue
        try:
            payload = update["payload"]
            if isinstance(payload, str):
                payload = json.loads(payload)
            await handle_update(payload, client)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Failed to process inbox update %s", update["update_key"])
            await fail_update(update["id"], safe_error(exc))
        else:
            await complete_update(update["id"])
            logger.info("Processed inbox update %s", update["update_key"])


async def _run_outbox_loop(client: MaxClient) -> None:
    loop = asyncio.get_running_loop()
    last_recovery = 0.0
    while True:
        touch_heartbeat("outbox")
        if loop.time() - last_recovery >= 30:
            await recover_expired_publications()
            last_recovery = loop.time()
        try:
            await process_pending_notifications(client)
            processed = await process_next_publication(client)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Publication outbox iteration failed")
            processed = False
        if not processed:
            await asyncio.sleep(0.5)


async def run_worker() -> None:
    settings.validate_runtime()
    await init_db_pool()
    await recover_stuck_updates()
    await recover_expired_publications()
    client = MaxClient()
    logger.info("Inbox worker started")
    logger.info("Publication outbox worker started")
    try:
        await asyncio.gather(_run_inbox_loop(client), _run_outbox_loop(client))
    finally:
        await client.aclose()
        await close_db_pool()
        logger.info("Inbox worker stopped")


if __name__ == "__main__":
    with suppress(KeyboardInterrupt):
        asyncio.run(run_worker())
