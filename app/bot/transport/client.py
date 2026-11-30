import asyncio
import logging
import mimetypes

import httpx

from bot.transport.documents import download_file as download_document
from bot.transport.documents import validate_media_url
from bot.transport.errors import MaxApiError
from config import settings

logger = logging.getLogger("max-bot.client")

WEBHOOK_URL = settings.MAX_WEBHOOK_URL
UPDATE_TYPES = [
    "message_created",
    "bot_started",
    "message_callback",
    "message_removed",
    "dialog_cleared",
]


class MaxClient:
    """Thin HTTP client for the MAX platform API."""

    def __init__(self) -> None:
        self._client = httpx.AsyncClient(
            base_url=settings.MAX_API_URL,
            headers={"Authorization": settings.max_bot_token},
            timeout=30.0,
        )
        self.bot_username: str = settings.MAX_BOT_USERNAME
        self._channel_send_lock = asyncio.Lock()
        self._last_channel_send: float | None = None

    def _build_body(
        self,
        text: str,
        buttons: list[list[dict]] | None,
        attachments: list[dict] | None = None,
    ) -> dict:
        body: dict = {"text": text, "format": "markdown"}
        combined = list(attachments or [])
        if buttons:
            combined.append({"type": "inline_keyboard", "payload": {"buttons": buttons}})
        if attachments is not None or buttons is not None:
            body["attachments"] = combined
        return body

    async def _wait_channel_rate_limit(self) -> None:
        async with self._channel_send_lock:
            loop = asyncio.get_running_loop()
            now = loop.time()
            if self._last_channel_send is not None:
                delay = 0.55 - (now - self._last_channel_send)
                if delay > 0:
                    await asyncio.sleep(delay)
            self._last_channel_send = asyncio.get_running_loop().time()

    async def send_message(
        self,
        chat_id: int | None,
        text: str,
        buttons: list[list[dict]] | None = None,
        user_id: int | None = None,
        attachments: list[dict] | None = None,
    ) -> dict:
        params: dict = {}
        if chat_id is not None:
            params["chat_id"] = chat_id
        elif user_id is not None:
            params["user_id"] = user_id
        else:
            raise ValueError("Either chat_id or user_id is required")

        if chat_id is not None and settings.MAX_CHANNEL_ID is not None and chat_id == settings.MAX_CHANNEL_ID:
            await self._wait_channel_rate_limit()
        response = await self._client.post(
            "/messages",
            params=params,
            json=self._build_body(text, buttons, attachments),
        )
        if response.is_error:
            try:
                error_data = response.json()
            except ValueError:
                error_data = {}
            code = error_data.get("code") if isinstance(error_data, dict) else None
            try:
                retry_after = int(response.headers.get("Retry-After", ""))
            except ValueError:
                retry_after = None
            raise MaxApiError(
                f"MAX POST /messages failed ({response.status_code})",
                status_code=response.status_code,
                code=code if isinstance(code, str) else None,
                retryable=response.status_code == 429 or code == "attachment.not.ready",
                ambiguous=response.status_code in (408, 409) or response.status_code >= 500,
                retry_after=retry_after,
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise MaxApiError(
                "MAX returned invalid JSON",
                status_code=response.status_code,
                ambiguous=True,
            ) from exc
        if isinstance(data, dict) and data.get("success") is False:
            raise MaxApiError("MAX rejected message publication", status_code=response.status_code, ambiguous=True)
        return data

    async def edit_message(self, message_id: str, text: str, buttons: list[list[dict]] | None = None) -> dict:
        response = await self._client.put(
            "/messages", params={"message_id": message_id}, json=self._build_body(text, buttons)
        )
        if response.is_error:
            logger.warning("MAX PUT /messages failed (%s)", response.status_code)
            return {}
        data = response.json()
        if isinstance(data, dict) and data.get("success") is False:
            logger.warning("MAX PUT /messages rejected")
            return {}
        return data

    async def answer_callback(self, callback_id: str, notification: str | None = None) -> dict:
        if not notification:
            return {}
        response = await self._client.post(
            "/answers", params={"callback_id": callback_id}, json={"notification": notification}
        )
        if response.is_error:
            logger.warning("MAX /answers failed (%s)", response.status_code)
            return {}
        return response.json()

    async def set_commands(self) -> dict:
        commands = [
            {"name": "start", "description": "🏠 Главное меню"},
        ]
        response = await self._client.patch("/me/commands", json={"commands": commands})
        if response.is_error:
            logger.warning("MAX PATCH /me/commands failed (%s)", response.status_code)
            return {}
        return response.json()

    async def set_webhook(self, url: str, secret: str) -> dict:
        if len(secret) < 32:
            raise ValueError("Webhook secret must contain at least 32 characters")
        body: dict = {"url": url, "update_types": UPDATE_TYPES, "secret": secret}
        response = await self._client.post("/subscriptions", json=body)
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict) and data.get("success") is False:
            raise RuntimeError("MAX rejected webhook subscription")
        return data

    async def get_subscriptions(self) -> list[dict]:
        response = await self._client.get("/subscriptions")
        response.raise_for_status()
        data = response.json()
        return (data.get("subscriptions") if isinstance(data, dict) else None) or []

    async def get_channel_admins(self, chat_id: int) -> list[dict]:
        response = await self._client.get(f"/chats/{chat_id}/members/admins")
        response.raise_for_status()
        data = response.json()
        members = data.get("members") if isinstance(data, dict) else None
        if not isinstance(members, list):
            members = data.get("admins") if isinstance(data, dict) else None
        return [
            member
            for member in (members or [])
            if isinstance(member, dict) and member.get("is_admin", True) is not False
        ]

    async def delete_subscription(self, url: str) -> dict:
        response = await self._client.delete("/subscriptions", params={"url": url})
        response.raise_for_status()
        return response.json()

    async def ensure_webhook(self, url: str, secret: str) -> dict:
        for sub in await self.get_subscriptions():
            if isinstance(sub, dict) and (old_url := sub.get("url")):
                await self.delete_subscription(old_url)
        result = await self.set_webhook(url, secret)
        await self.set_commands()
        me = await self._client.get("/me")
        if (
            me.is_success
            and isinstance((data := me.json()), dict)
            and isinstance(data.get("username"), str)
            and not settings.MAX_BOT_USERNAME
        ):
            self.bot_username = data["username"]
        return result

    async def upload_image(self, image_bytes: bytes, filename: str = "image.jpg") -> dict:
        upload = await self._client.post("/uploads", params={"type": "image"})
        upload.raise_for_status()
        upload_url = upload.json().get("url")
        if not isinstance(upload_url, str) or not upload_url:
            raise RuntimeError("MAX upload response does not contain url")
        validate_media_url(upload_url)
        content_type = mimetypes.guess_type(filename)[0] or "image/jpeg"
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=False) as upload_client:
            uploaded = await upload_client.post(
                upload_url,
                files={"data": (filename, image_bytes, content_type)},
            )
        uploaded.raise_for_status()
        payload = uploaded.json()
        if not isinstance(payload, dict):
            raise RuntimeError("MAX image upload returned an invalid payload")
        return payload

    async def download_file(self, url: str) -> bytes:
        return await download_document(url)

    async def aclose(self) -> None:
        await self._client.aclose()
