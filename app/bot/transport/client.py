import asyncio
import logging
import mimetypes

import httpx

from bot.transport.documents import download_file as download_document
from bot.transport.documents import validate_media_url
from bot.transport.errors import MaxApiError
from config import settings
from observability import observe_max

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
        self.bot_user_id: int | None = None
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
        async with observe_max("send_message") as observation:
            response = await self._client.post(
                "/messages",
                params=params,
                json=self._build_body(text, buttons, attachments),
            )
            observation.set_status(response.status_code)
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

    async def edit_message(
        self,
        message_id: str,
        text: str,
        buttons: list[list[dict]] | None = None,
        attachments: list[dict] | None = None,
    ) -> dict:
        async with observe_max("edit_message") as observation:
            response = await self._client.put(
                "/messages",
                params={"message_id": message_id},
                json=self._build_body(text, buttons, attachments),
            )
            observation.set_status(response.status_code)
        if response.is_error:
            logger.warning("MAX PUT /messages failed (%s)", response.status_code)
            return {}
        data = response.json()
        if isinstance(data, dict) and data.get("success") is False:
            logger.warning("MAX PUT /messages rejected")
            return {}
        return data

    async def edit_publication(
        self,
        message_id: str,
        text: str,
        buttons: list[list[dict]],
        attachments: list[dict],
    ) -> dict:
        await self._wait_channel_rate_limit()
        async with observe_max("edit_message") as observation:
            response = await self._client.put(
                "/messages",
                params={"message_id": message_id},
                json=self._build_body(text, buttons, attachments),
            )
            observation.set_status(response.status_code)
        if response.is_error:
            data = self._error_payload(response)
            try:
                retry_after = int(response.headers.get("Retry-After", ""))
            except ValueError:
                retry_after = None
            raise MaxApiError(
                "MAX rejected publication edit",
                status_code=response.status_code,
                code=data.get("code"),
                retryable=response.status_code == 429 or data.get("code") == "attachment.not.ready",
                ambiguous=response.status_code in (408, 409) or response.status_code >= 500,
                retry_after=retry_after,
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise MaxApiError("MAX returned invalid JSON", status_code=response.status_code, ambiguous=True) from exc
        if not isinstance(data, dict) or data.get("success") is not True:
            raise MaxApiError(
                "MAX rejected publication edit",
                status_code=response.status_code,
                code=data.get("code") if isinstance(data, dict) else None,
                ambiguous=True,
            )
        return data

    @staticmethod
    def _error_payload(response: httpx.Response) -> dict:
        try:
            data = response.json()
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    async def delete_message(self, message_id: str) -> dict:
        await self._wait_channel_rate_limit()
        async with observe_max("delete_message") as observation:
            response = await self._client.delete("/messages", params={"message_id": message_id})
            observation.set_status(response.status_code)
        if response.is_error:
            data = self._error_payload(response)
            try:
                retry_after = int(response.headers.get("Retry-After", ""))
            except ValueError:
                retry_after = None
            raise MaxApiError(
                "MAX rejected message deletion",
                status_code=response.status_code,
                code=data.get("code"),
                retryable=response.status_code == 429,
                ambiguous=response.status_code in (408, 409) or response.status_code >= 500,
                retry_after=retry_after,
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise MaxApiError("MAX returned invalid JSON", status_code=response.status_code, ambiguous=True) from exc
        if not isinstance(data, dict) or data.get("success") is not True:
            raise MaxApiError(
                "MAX rejected message deletion",
                status_code=response.status_code,
                code=data.get("code") if isinstance(data, dict) else None,
                ambiguous=True,
            )
        return data

    async def get_message(self, message_id: str) -> dict:
        async with observe_max("get_message") as observation:
            response = await self._client.get(f"/messages/{message_id}")
            observation.set_status(response.status_code)
        if response.is_error:
            data = self._error_payload(response)
            try:
                retry_after = int(response.headers.get("Retry-After", ""))
            except ValueError:
                retry_after = None
            raise MaxApiError(
                "MAX could not return message",
                status_code=response.status_code,
                code=data.get("code"),
                retryable=response.status_code == 429,
                ambiguous=response.status_code in (408, 409) or response.status_code >= 500,
                retry_after=retry_after,
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise MaxApiError("MAX returned invalid JSON", status_code=response.status_code, ambiguous=True) from exc
        if not isinstance(data, dict):
            raise MaxApiError("MAX returned an invalid message", status_code=response.status_code, ambiguous=True)
        return data

    async def answer_callback(self, callback_id: str, notification: str | None = None) -> dict:
        if not notification:
            return {}
        async with observe_max("answer_callback") as observation:
            response = await self._client.post(
                "/answers", params={"callback_id": callback_id}, json={"notification": notification}
            )
            observation.set_status(response.status_code)
        if response.is_error:
            logger.warning("MAX /answers failed (%s)", response.status_code)
            return {}
        return response.json()

    async def set_commands(self) -> dict:
        commands = [
            {"name": "start", "description": "🏠 Главное меню"},
        ]
        async with observe_max("set_commands") as observation:
            response = await self._client.patch("/me/commands", json={"commands": commands})
            observation.set_status(response.status_code)
        if response.is_error:
            logger.warning("MAX PATCH /me/commands failed (%s)", response.status_code)
            return {}
        return response.json()

    async def set_webhook(self, url: str, secret: str) -> dict:
        if len(secret) < 32:
            raise ValueError("Webhook secret must contain at least 32 characters")
        body: dict = {"url": url, "update_types": UPDATE_TYPES, "secret": secret}
        async with observe_max("set_webhook") as observation:
            response = await self._client.post("/subscriptions", json=body)
            observation.set_status(response.status_code)
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict) and data.get("success") is False:
            raise RuntimeError("MAX rejected webhook subscription")
        return data

    async def get_subscriptions(self) -> list[dict]:
        async with observe_max("get_subscriptions") as observation:
            response = await self._client.get("/subscriptions")
            observation.set_status(response.status_code)
        response.raise_for_status()
        data = response.json()
        return (data.get("subscriptions") if isinstance(data, dict) else None) or []

    async def get_channel_admins(self, chat_id: int) -> list[dict]:
        async with observe_max("get_channel_admins") as observation:
            response = await self._client.get(f"/chats/{chat_id}/members/admins")
            observation.set_status(response.status_code)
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
        async with observe_max("delete_subscription") as observation:
            response = await self._client.delete("/subscriptions", params={"url": url})
            observation.set_status(response.status_code)
        response.raise_for_status()
        return response.json()

    async def get_me(self) -> dict:
        async with observe_max("get_me") as observation:
            response = await self._client.get("/me")
            observation.set_status(response.status_code)
        if response.is_error:
            response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise MaxApiError("MAX returned invalid bot info", status_code=response.status_code, ambiguous=True)
        user_id = data.get("user_id")
        if isinstance(user_id, int):
            self.bot_user_id = user_id
        username = data.get("username")
        if isinstance(username, str) and not settings.MAX_BOT_USERNAME:
            self.bot_username = username
        return data

    async def ensure_webhook(self, url: str, secret: str) -> dict:
        for sub in await self.get_subscriptions():
            if isinstance(sub, dict) and (old_url := sub.get("url")):
                await self.delete_subscription(old_url)
        result = await self.set_webhook(url, secret)
        await self.set_commands()
        await self.get_me()
        return result

    async def upload_image(self, image_bytes: bytes, filename: str = "image.jpg") -> dict:
        async with observe_max("upload_image") as observation:
            upload = await self._client.post("/uploads", params={"type": "image"})
            observation.set_status(upload.status_code)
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
            observation.set_status(uploaded.status_code)
            uploaded.raise_for_status()
            payload = uploaded.json()
        if not isinstance(payload, dict):
            raise RuntimeError("MAX image upload returned an invalid payload")
        return payload

    async def download_file(self, url: str) -> bytes:
        async with observe_max("download_file"):
            return await download_document(url)

    async def aclose(self) -> None:
        await self._client.aclose()
