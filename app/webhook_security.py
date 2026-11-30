import hashlib
import json

from fastapi import HTTPException, Request

from config import settings

ALLOWED_UPDATE_TYPES = {
    "message_created",
    "bot_started",
    "message_callback",
    "message_removed",
    "dialog_cleared",
}


def _reject_constant(value: str):
    raise ValueError(f"Invalid JSON constant: {value}")


async def read_json_body(request: Request) -> dict:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="unsupported media type")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            declared_length = int(content_length)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="invalid content length") from exc
        if declared_length < 0:
            raise HTTPException(status_code=400, detail="invalid content length")
        if declared_length > settings.MAX_WEBHOOK_BODY_BYTES:
            raise HTTPException(status_code=413, detail="request too large")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > settings.MAX_WEBHOOK_BODY_BYTES:
            raise HTTPException(status_code=413, detail="request too large")
    try:
        payload = json.loads(body, parse_constant=_reject_constant)
    except (ValueError, UnicodeDecodeError, RecursionError) as exc:
        raise HTTPException(status_code=400, detail="invalid json") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="invalid payload")
    return payload


def _valid_identifier(value, *, allow_negative: bool = False) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return value != 0 and (allow_negative or value > 0)
    if isinstance(value, str) and value.removeprefix("-").isdigit():
        return 0 < len(value.lstrip("-")) <= 20 and (allow_negative or not value.startswith("-"))
    return False


def _valid_text(value, limit: int) -> bool:
    return isinstance(value, str) and len(value) <= limit and "\x00" not in value


def validate_update(payload: dict) -> bool:
    update_type = payload.get("update_type")
    if update_type not in ALLOWED_UPDATE_TYPES:
        return False
    callback = payload.get("callback")
    if isinstance(callback, dict):
        if not _valid_text(callback.get("payload", ""), settings.MAX_CALLBACK_LENGTH):
            return False
        if not _valid_text(callback.get("callback_id", ""), settings.MAX_MID_LENGTH):
            return False
    message = payload.get("message")
    if not isinstance(message, dict) and isinstance(callback, dict):
        message = callback.get("message")
    if isinstance(message, dict):
        body = message.get("body")
        if not isinstance(body, dict):
            return False
        if not _valid_text(body.get("text", ""), settings.MAX_TEXT_LENGTH):
            return False
        if not _valid_text(body.get("mid", ""), settings.MAX_MID_LENGTH):
            return False
        attachments = body.get("attachments", [])
        if not isinstance(attachments, list) or len(attachments) > settings.MAX_ATTACHMENTS:
            return False
        for attachment in attachments:
            if not isinstance(attachment, dict) or not _valid_text(attachment.get("type", ""), 32):
                return False
            attachment_payload = attachment.get("payload")
            if not isinstance(attachment_payload, dict):
                return False
            if not _valid_text(attachment_payload.get("url", ""), settings.MAX_MEDIA_URL_LENGTH):
                return False
    if update_type == "bot_started" and not _valid_text(payload.get("payload", ""), settings.MAX_CALLBACK_LENGTH):
        return False
    for container in (payload, callback):
        if isinstance(container, dict):
            if "chat_id" in container and not _valid_identifier(container["chat_id"], allow_negative=True):
                return False
            if "user_id" in container and not _valid_identifier(container["user_id"]):
                return False
    return True


def update_key(payload: dict) -> str:
    callback = payload.get("callback")
    if isinstance(callback, dict) and callback.get("callback_id"):
        raw = f"callback:{callback['callback_id']}"
    else:
        message = payload.get("message")
        body = message.get("body") if isinstance(message, dict) else None
        raw = f"message:{body['mid']}" if isinstance(body, dict) and body.get("mid") else ""
    if not raw:
        canonical = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
        raw = f"payload:{canonical}"
    return hashlib.sha256(raw.encode()).hexdigest()
