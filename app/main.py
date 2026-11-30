import asyncio
import hashlib
import hmac
import logging
import time
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from bot.parsing.updates import extract_user_id
from bot.transport.client import MaxClient
from config import settings
from db import close_db_pool, enqueue_update, get_db_pool, init_db_pool
from db_metrics import register_db_pool_collector
from logging_safe import configure_logging
from observability import (
    BOT_READY,
    BOT_WEBHOOK_READY,
    WEBHOOK_DURATION,
    WEBHOOK_REQUESTS,
    WEBHOOK_RESULTS,
)
from services.channel.admins import refresh_channel_admins
from services.rate_limit import allow_request
from webhook_security import read_json_body, update_key, validate_update

configure_logging(
    (
        settings.max_bot_token,
        settings.webhook_secret,
        settings.deepseek_api_key,
        settings.dadata_api_key,
        settings.service_admin_token,
    )
)
logger = logging.getLogger("max-bot")

_webhook_ready = False
_status_lock = asyncio.Lock()
_status_cache: dict = {"checked_at": 0.0, "data": None}


async def _register_webhook_forever(client: MaxClient) -> None:
    global _webhook_ready
    delay = 5
    while True:
        try:
            await client.ensure_webhook(settings.MAX_WEBHOOK_URL, settings.webhook_secret)
        except asyncio.CancelledError:
            raise
        except Exception:
            _webhook_ready = False
            BOT_WEBHOOK_READY.set(0)
            logger.exception("Failed to register webhook, retrying in %ss", delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 300)
        else:
            _webhook_ready = True
            BOT_WEBHOOK_READY.set(1)
            logger.info("Webhook is ready")
            return


async def _refresh_channel_admins_forever(client: MaxClient) -> None:
    while True:
        try:
            await refresh_channel_admins(client)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Channel admin refresh failed")
        await asyncio.sleep(max(settings.CHANNEL_ADMIN_CACHE_TTL, 30))


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_runtime()
    BOT_READY.set(0)
    BOT_WEBHOOK_READY.set(0)
    await init_db_pool()
    register_db_pool_collector()
    client = MaxClient()
    app.state.max_client = client
    logger.info("Database pool started")
    registration_task = asyncio.create_task(_register_webhook_forever(client), name="max-webhook-registration")
    admin_refresh_task = asyncio.create_task(_refresh_channel_admins_forever(client), name="max-channel-admin-refresh")
    try:
        yield
    finally:
        admin_refresh_task.cancel()
        registration_task.cancel()
        with suppress(asyncio.CancelledError):
            await admin_refresh_task
        with suppress(asyncio.CancelledError):
            await registration_task
        await client.aclose()
        await close_db_pool()
        BOT_READY.set(0)
        BOT_WEBHOOK_READY.set(0)
        logger.info("Background tasks stopped")


_update_key = update_key

app = FastAPI(title="MAX Bot", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def webhook_metrics(request: Request, call_next):
    if request.url.path != "/webhook":
        return await call_next(request)
    started = time.monotonic()
    response = await call_next(request)
    status = str(response.status_code)
    WEBHOOK_REQUESTS.labels(status).inc()
    WEBHOOK_DURATION.labels(status).observe(time.monotonic() - started)
    return response


@app.get("/metrics")
async def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/")
@app.get("/healthz")
async def healthcheck():
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    if not _webhook_ready:
        raise HTTPException(status_code=503, detail="not ready")
    try:
        async with get_db_pool().acquire() as conn:
            await conn.fetchval("SELECT 1")
    except Exception as exc:
        BOT_READY.set(0)
        raise HTTPException(status_code=503, detail="database not ready") from exc
    BOT_READY.set(1)
    return {"status": "ready"}


@app.post("/webhook")
async def webhook(request: Request):
    headers = request.headers.getlist("X-Max-Bot-Api-Secret")
    if len(headers) != 1 or len(headers[0]) > 256:
        raise HTTPException(status_code=403, detail="invalid secret")
    if not hmac.compare_digest(headers[0].encode(), settings.webhook_secret.encode()):
        raise HTTPException(status_code=403, detail="invalid secret")

    client_ip = request.client.host if request.client else "unknown"
    rate_key = "webhook:" + hashlib.sha256(client_ip.encode()).hexdigest()
    if not await allow_request(rate_key, settings.WEBHOOK_RATE_LIMIT, settings.WEBHOOK_RATE_WINDOW):
        raise HTTPException(status_code=429, detail="rate limited")

    payload = await read_json_body(request)
    if not validate_update(payload):
        WEBHOOK_RESULTS.labels("ignored").inc()
        return {"ok": True, "ignored": True}
    key = update_key(payload)
    user_id = extract_user_id(payload)
    if user_id is not None and user_id <= 0:
        user_id = None
    if not await enqueue_update(key, payload, user_id=user_id):
        logger.info("Duplicate webhook ignored: %s", key[:16])
        WEBHOOK_RESULTS.labels("duplicate").inc()
        return {"ok": True, "duplicate": True}
    WEBHOOK_RESULTS.labels("accepted").inc()
    logger.info("Webhook enqueued: %s", key[:16])
    return {"ok": True}


@app.get("/webhook/status")
async def webhook_status(request: Request):
    token = settings.service_admin_token
    if not token:
        raise HTTPException(status_code=404)
    provided = request.headers.get("authorization", "")
    expected = f"Bearer {token}"
    if len(provided) > 512 or not hmac.compare_digest(provided.encode(), expected.encode()):
        raise HTTPException(status_code=401)

    async with _status_lock:
        if time.monotonic() - _status_cache["checked_at"] < 10 and _status_cache["data"] is not None:
            return _status_cache["data"]
        try:
            subscriptions = await request.app.state.max_client.get_subscriptions()
        except Exception as exc:
            logger.exception("Failed to fetch subscriptions")
            raise HTTPException(status_code=502) from exc
        data = {
            "ok": True,
            "registration_ready": _webhook_ready,
            "subscription_count": len(subscriptions),
            "matches_expected": any(isinstance(item, dict) and item.get("url") == settings.MAX_WEBHOOK_URL for item in subscriptions),
        }
        _status_cache.update(checked_at=time.monotonic(), data=data)
        return data
