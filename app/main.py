import asyncio
import hashlib
import hmac
import json
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from bot.transport.client import WEBHOOK_URL, MaxClient
from config import settings
from db import close_db_pool, enqueue_update, init_db_pool
from services.channel.admins import refresh_channel_admins

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("max-bot")

max_client = MaxClient()


def _update_key(payload: dict) -> str:
    callback = payload.get("callback")
    if isinstance(callback, dict) and callback.get("callback_id"):
        return f"callback:{callback['callback_id']}"
    message = payload.get("message")
    body = message.get("body") if isinstance(message, dict) else None
    if isinstance(body, dict) and body.get("mid"):
        return f"message:{body['mid']}"
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return f"payload:{hashlib.sha256(raw.encode()).hexdigest()}"


async def _register_webhook_forever() -> None:
    """Register the webhook on startup and retry until MAX accepts it."""
    delay = 5
    while True:
        try:
            await max_client.ensure_webhook(
                WEBHOOK_URL,
                settings.MAX_WEBHOOK_SECRET or None,
            )
            logger.info("Webhook is ready: %s", WEBHOOK_URL)
            return
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Failed to register webhook, retrying in %ss", delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 300)


async def _refresh_channel_admins_forever() -> None:
    while True:
        try:
            await refresh_channel_admins(max_client)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Channel admin refresh failed")
        await asyncio.sleep(max(settings.CHANNEL_ADMIN_CACHE_TTL, 30))


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db_pool()
    logger.info("Database pool started")

    registration_task = asyncio.create_task(_register_webhook_forever(), name="max-webhook-registration")
    admin_refresh_task = asyncio.create_task(_refresh_channel_admins_forever(), name="max-channel-admin-refresh")

    try:
        yield
    finally:
        admin_refresh_task.cancel()
        registration_task.cancel()
        with suppress(asyncio.CancelledError):
            await admin_refresh_task
        with suppress(asyncio.CancelledError):
            await registration_task
        logger.info("Background tasks stopped")

        await max_client.aclose()
        await close_db_pool()
        logger.info("Database pool closed")


app = FastAPI(title="MAX Bot", lifespan=lifespan)


@app.get("/")
async def healthcheck():
    return {"status": "ok", "service": "max-bot", "transport": "webhook"}


@app.post("/webhook")
async def webhook(request: Request):
    """Receive MAX updates. MAX expects HTTP 200 within 30 seconds."""
    if settings.MAX_WEBHOOK_SECRET:
        provided = request.headers.get("X-Max-Bot-Api-Secret", "")
        if not hmac.compare_digest(provided, settings.MAX_WEBHOOK_SECRET):
            client = request.client.host if request.client else "unknown"
            logger.warning("Rejected webhook with invalid secret (client=%s)", client)
            raise HTTPException(status_code=403, detail="invalid secret")

    try:
        payload = await request.json()
    except Exception as exc:
        logger.warning("Webhook body is not valid JSON")
        raise HTTPException(status_code=400, detail="invalid json") from exc

    if not isinstance(payload, dict):
        logger.warning("Webhook body is not a JSON object: %r", payload)
        raise HTTPException(status_code=400, detail="invalid payload")

    update_key = _update_key(payload)
    if not await enqueue_update(update_key, payload):
        logger.info("Duplicate webhook ignored: %s", update_key)
        return {"ok": True, "duplicate": True}
    logger.info("Webhook enqueued: %s", update_key)
    return {"ok": True}


@app.get("/webhook/status")
async def webhook_status():
    """Show the subscriptions MAX currently has for this bot."""
    try:
        subscriptions = await max_client.get_subscriptions()
    except Exception:
        logger.exception("Failed to fetch subscriptions")
        return JSONResponse(
            status_code=502,
            content={"ok": False, "url": WEBHOOK_URL},
        )
    return {"ok": True, "url": WEBHOOK_URL, "subscriptions": subscriptions}
