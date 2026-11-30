import asyncio
import json
import logging
from contextlib import suppress

from bot.handlers import handle_update
from bot.transport.client import MaxClient
from db import (
    claim_next_update,
    close_db_pool,
    complete_update,
    fail_update,
    init_db_pool,
    recover_stuck_updates,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("max-bot.worker")


async def run_worker() -> None:
    await init_db_pool()
    await recover_stuck_updates()
    client = MaxClient()
    logger.info("Inbox worker started")
    try:
        while True:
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
                await fail_update(update["id"], str(exc))
            else:
                await complete_update(update["id"])
                logger.info("Processed inbox update %s", update["update_key"])
    finally:
        await client.aclose()
        await close_db_pool()
        logger.info("Inbox worker stopped")


if __name__ == "__main__":
    with suppress(KeyboardInterrupt):
        asyncio.run(run_worker())
