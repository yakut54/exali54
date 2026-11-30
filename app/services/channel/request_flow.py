import re
from dataclasses import asdict, dataclass
from decimal import Decimal

from services.channel.dto import ChannelRequestItem, ParsedChannelRequest
from services.channel.formatter import format_channel_request
from services.channel.metrics import ChannelRequestMetrics, calculate_request_metrics
from services.channel.request_parser import parse_channel_request
from services.channel.validation import ChannelRequestValidation, normalize_phone, validate_channel_request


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
        if values.get(key) is not None:
            try:
                values[key] = Decimal(str(values[key]))
            except Exception:
                values[key] = None
    return values


def _parsed_to_dict(parsed: ParsedChannelRequest) -> dict:
    return _jsonable(asdict(parsed))


def _parsed_from_dict(data: dict) -> ParsedChannelRequest | None:
    if not isinstance(data, dict):
        return None
    values = _decimal_fields(dict(data))
    items = []
    for raw_item in values.pop("additional_items", []) or []:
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


def request_context(raw_text: str, parsed: ParsedChannelRequest) -> dict:
    return {"raw_text": raw_text, "parsed": _parsed_to_dict(parsed)}


def parsed_from_context(context: dict | None) -> tuple[str | None, ParsedChannelRequest | None]:
    if not isinstance(context, dict):
        return None, None
    raw_text = context.get("raw_text") if isinstance(context.get("raw_text"), str) else None
    parsed_data = context.get("parsed")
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


async def prepare_channel_request(raw_text: str) -> PreparedChannelRequest:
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
