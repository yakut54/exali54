import json
import re
from dataclasses import asdict, dataclass
from decimal import Decimal

from config import settings
from services.channel.dto import ChannelRequestItem, ParsedChannelRequest
from services.channel.formatter import format_channel_request
from services.channel.metrics import ChannelRequestMetrics, calculate_request_metrics
from services.channel.numbers import parse_decimal
from services.channel.request_parser import parse_channel_request
from services.channel.validation import ChannelRequestValidation, normalize_phone, validate_channel_request
from services.rate_limit import allow_request


@dataclass(frozen=True)
class PreparedChannelRequest:
    parsed: ParsedChannelRequest | None
    validation: ChannelRequestValidation
    metrics: ChannelRequestMetrics | None
    formatted_text: str | None
    additional_metrics: tuple[ChannelRequestMetrics, ...] = ()


def _jsonable(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _decimal_fields(values: dict) -> dict:
    for key in ("weight_t", "rate_value"):
        maximum = settings.MAX_WEIGHT_T if key == "weight_t" else settings.MAX_TOTAL_RATE
        values[key] = parse_decimal(values.get(key), maximum=maximum)
    return values


def _parsed_to_dict(parsed: ParsedChannelRequest) -> dict:
    return _jsonable(asdict(parsed))


def _parsed_from_dict(data: dict) -> ParsedChannelRequest | None:
    if not isinstance(data, dict):
        return None
    values = _decimal_fields(dict(data))
    items = []
    raw_items = values.pop("additional_items", []) or []
    if not isinstance(raw_items, list):
        raw_items = []
    for raw_item in raw_items[: settings.MAX_ADDITIONAL_ITEMS]:
        if not isinstance(raw_item, dict):
            continue
        try:
            items.append(ChannelRequestItem(**_decimal_fields(dict(raw_item))))
        except TypeError:
            continue
    values["additional_items"] = tuple(items)
    try:
        return ParsedChannelRequest(**values)
    except TypeError:
        return None


def request_context(raw_text: str, parsed: ParsedChannelRequest, attachments: list[dict] | None = None) -> dict:
    return {"raw_text": raw_text, "parsed": _parsed_to_dict(parsed), "attachments": attachments or []}


def _context_dict(context: dict | str | None) -> dict | None:
    if isinstance(context, str):
        try:
            context = json.loads(context)
        except (ValueError, TypeError):
            return None
    return context if isinstance(context, dict) else None


def attachments_from_context(context: dict | str | None) -> list[dict]:
    data = _context_dict(context)
    attachments = data.get("attachments") if data else None
    return attachments if isinstance(attachments, list) else []


def parsed_from_context(context: dict | str | None) -> tuple[str | None, ParsedChannelRequest | None]:
    data = _context_dict(context)
    if data is None:
        return None, None
    raw_text = data.get("raw_text") if isinstance(data.get("raw_text"), str) else None
    parsed_data = data.get("parsed")
    parsed = _parsed_from_dict(parsed_data) if isinstance(parsed_data, dict) else None
    return raw_text, parsed


async def prepare_from_parsed(parsed: ParsedChannelRequest) -> PreparedChannelRequest:
    validation = validate_channel_request(parsed)
    if not validation.ok:
        return PreparedChannelRequest(parsed, validation, None, None)
    metrics = await calculate_request_metrics(parsed)
    additional_metrics = tuple(
        [await calculate_request_metrics(item) for item in parsed.additional_items]
    )
    formatted = format_channel_request(
        parsed,
        metrics,
        validation.phone,
        additional_metrics=additional_metrics,
    )
    return PreparedChannelRequest(parsed, validation, metrics, formatted, additional_metrics)


def _rate_limited_request() -> PreparedChannelRequest:
    validation = ChannelRequestValidation(
        ok=False,
        phone=None,
        missing_type=False,
        missing_phone=False,
        missing_content=False,
        parse_failed=False,
        message="⏳ Слишком много запросов. Попробуй через минуту.",
    )
    return PreparedChannelRequest(None, validation, None, None)


async def prepare_channel_request(raw_text: str, user_id: int | None = None) -> PreparedChannelRequest:
    if user_id is not None and not await allow_request(
        f"llm:{user_id}", settings.LLM_RATE_LIMIT, settings.LLM_RATE_WINDOW
    ):
        return _rate_limited_request()
    parsed = await parse_channel_request(raw_text)
    if parsed is None:
        return PreparedChannelRequest(None, validate_channel_request(None), None, None)
    return await prepare_from_parsed(parsed)


def request_type_from_text(text: str) -> str | None:
    lowered = text.lower()
    if re.search(r"\b(груз|грузовой|грузовая|cargo)\b", lowered):
        return "cargo"
    if re.search(r"\b(транспорт|машина|фура|газель|самосвал|transport)\b", lowered):
        return "transport"
    return None


def is_full_request_text(text: str) -> bool:
    clean = text.strip()
    if normalize_phone(clean) and len(clean) <= 20:
        return False
    return len(clean) >= 20
