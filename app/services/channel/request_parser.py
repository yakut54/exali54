import json
import logging
from dataclasses import replace
from pathlib import Path

import httpx

from config import settings
from logging_safe import safe_error
from services.channel.basic_fallbacks import contact_name
from services.channel.dto import ParsedChannelRequest
from services.channel.fallbacks import apply_fallbacks
from services.channel.item_parser import parse_additional_items
from services.channel.numbers import parse_decimal
from services.channel.segmentation import apply_primary_only_policy, segment_request_text
from services.channel.validation import extract_phone, mask_phones
from services.cities_dict import extract_explicit_route, normalize_city_name

logger = logging.getLogger("max-bot.channel.parser")
_PROMPT_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "channel_request_parser.txt"
SYSTEM_PROMPT = _PROMPT_PATH.read_text(encoding="utf-8").strip()


def _text(value) -> str | None:
    if not isinstance(value, str):
        return None
    clean = value.strip()
    if not clean or len(clean) > settings.MAX_FIELD_LENGTH or "\x00" in clean:
        return None
    return clean


async def parse_channel_request(text: str) -> ParsedChannelRequest | None:
    clean_text = text.strip()
    if not clean_text or len(clean_text) > settings.MAX_TEXT_LENGTH or not settings.deepseek_api_key:
        return None

    segmented = segment_request_text(clean_text)
    phone = extract_phone(clean_text)
    primary_masked = mask_phones(segmented.primary)
    if segmented.additional:
        additional_masked = mask_phones(segmented.additional)
        llm_text = f"ОСНОВНОЙ БЛОК:\n{primary_masked}\n\nДОПОЛНИТЕЛЬНЫЙ БЛОК:\n{additional_masked}"
    else:
        llm_text = primary_masked
    headers = {"Authorization": f"Bearer {settings.deepseek_api_key}"}
    body = {
        "model": "deepseek/deepseek-chat",
        "temperature": 0,
        "max_tokens": 2000,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": llm_text},
        ],
    }
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(settings.DEEPSEEK_API_URL, headers=headers, json=body)
            response.raise_for_status()
            if len(response.content) > settings.MAX_LLM_RESPONSE_BYTES:
                return None
            choices = response.json().get("choices") or []
            if not choices:
                return None
            content = choices[0].get("message", {}).get("content", "")
            data = json.loads(content)
    except Exception as exc:
        logger.warning("Failed to parse channel request via LLM: %s", safe_error(exc))
        return None

    if not isinstance(data, dict):
        return None

    request_type = data.get("type") if data.get("type") in ("cargo", "transport") else None
    from_city = _text(data.get("from_city"))
    to_city = _text(data.get("to_city"))
    explicit_route = extract_explicit_route(primary_masked)
    if explicit_route:
        from_city, to_city = explicit_route
        logger.info("Using explicit route cities from source text")
    rate_type = data.get("rate_type") if data.get("rate_type") in ("total", "per_ton", "per_km") else None
    vat = data.get("vat") if isinstance(data.get("vat"), bool) else None
    phone = phone or _text(data.get("phone"))
    if rate_type in ("per_ton", "per_km") and (rate_value := parse_decimal(data.get("rate_value"))) is not None:
        rate_value = rate_value if rate_value <= settings.MAX_UNIT_RATE else None
    else:
        rate_value = parse_decimal(data.get("rate_value"))

    parsed = ParsedChannelRequest(
        type=request_type,
        from_city=normalize_city_name(from_city) if from_city else None,
        to_city=normalize_city_name(to_city) if to_city else None,
        cargo_name=_text(data.get("cargo_name")),
        body_type=_text(data.get("body_type")),
        vehicle_type=_text(data.get("vehicle_type")),
        weight_t=parse_decimal(data.get("weight_t"), maximum=settings.MAX_WEIGHT_T),
        cargo_date=_text(data.get("cargo_date")),
        rate_type=rate_type,
        rate_value=rate_value,
        vat=vat,
        phone=phone,
        details=_text(data.get("details")),
        loading_type=_text(data.get("loading_type")),
        unloading_type=_text(data.get("unloading_type")),
        documents=_text(data.get("documents")),
        payment_terms=_text(data.get("payment_terms")),
        load_type=_text(data.get("load_type")),
        vehicle_requirements=_text(data.get("vehicle_requirements")),
        vehicle_dimensions=_text(data.get("vehicle_dimensions")),
        additional_routes=_text(data.get("additional_routes")),
        contact_name=_text(data.get("contact_name")),
        additional_items=parse_additional_items(data, request_type),
    )
    if segmented.additional:
        additional = mask_phones(segmented.additional).replace("[PHONE]", "").strip()
        parsed = replace(parsed, additional_routes=additional or None)
    parsed = apply_primary_only_policy(parsed, segmented)
    parsed = apply_fallbacks(parsed, segmented.primary)
    return replace(parsed, contact_name=parsed.contact_name or contact_name(clean_text))
