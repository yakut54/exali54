import asyncio
import json
import logging
import time
from contextlib import suppress

from prometheus_client import start_http_server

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
from db_metrics import collect_db_metrics, register_db_pool_collector
from logging_safe import configure_logging, safe_error
from observability import (
    INBOX_PROCESSED,
    OUTBOX_LEASE_EXPIRATIONS,
    WORKER_HEARTBEAT,
    WORKER_ITERATION_DURATION,
    WORKER_ITERATIONS,
)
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


def _heartbeat(loop: str) -> None:
    touch_heartbeat(loop)
    WORKER_HEARTBEAT.labels(loop).set(time.time())


def _iteration(loop: str, outcome: str, started: float) -> None:
    WORKER_ITERATIONS.labels(loop, outcome).inc()
    WORKER_ITERATION_DURATION.labels(loop, outcome).observe(time.monotonic() - started)


async def _run_inbox_loop(client: MaxClient) -> None:
    while True:
        _heartbeat("inbox")
        started = time.monotonic()
        update = None
        try:
            update = await claim_next_update()
            if update is None:
                _iteration("inbox", "empty", started)
                await asyncio.sleep(0.5)
                continue
            payload = update["payload"]
            if isinstance(payload, str):
                payload = json.loads(payload)
            await handle_update(payload, client)
            await complete_update(update["id"])
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Failed to process inbox update")
            INBOX_PROCESSED.labels("error").inc()
            _iteration("inbox", "error", started)
            if update is not None:
                try:
                    await fail_update(update["id"], safe_error(exc))
                except Exception:
                    logger.exception("Failed to mark inbox update as failed")
            await asyncio.sleep(0.5)
        else:
            INBOX_PROCESSED.labels("success").inc()
            _iteration("inbox", "success", started)
            logger.info("Processed inbox update %s", update["update_key"][:16])


async def _run_outbox_loop(client: MaxClient) -> None:
    loop = asyncio.get_running_loop()
    last_recovery = 0.0
    last_metrics = 0.0
    while True:
        _heartbeat("outbox")
        started = time.monotonic()
        try:
            if loop.time() - last_recovery >= 30:
                expired = await recover_expired_publications()
                if expired:
                    OUTBOX_LEASE_EXPIRATIONS.inc(expired)
                last_recovery = loop.time()
            if loop.time() - last_metrics >= 15:
                await collect_db_metrics()
                last_metrics = loop.time()
            await process_pending_notifications(client)
            processed = await process_next_publication(client)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Publication outbox iteration failed")
            _iteration("outbox", "error", started)
            processed = False
        else:
            _iteration("outbox", "success" if processed else "empty", started)
        if not processed:
            await asyncio.sleep(0.5)


async def run_worker() -> None:
    settings.validate_runtime()
    await init_db_pool()
    register_db_pool_collector()
    await recover_stuck_updates()
    await recover_expired_publications()
    start_http_server(settings.WORKER_METRICS_PORT)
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
