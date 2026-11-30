import json
import logging
import re
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from pathlib import Path

import httpx

from config import settings
from services.channel.basic_fallbacks import contact_name
from services.channel.dto import ParsedChannelRequest
from services.channel.fallbacks import apply_fallbacks
from services.channel.item_parser import parse_additional_items
from services.channel.segmentation import apply_primary_only_policy, segment_request_text
from services.cities_dict import extract_explicit_route, normalize_city_name

logger = logging.getLogger("max-bot.channel.parser")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+7|8)[\s\-()]*\d{3}[\s\-()]*\d{3}[\s\-()]*\d{2}[\s\-()]*\d{2}(?!\d)")
_PROMPT_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "channel_request_parser.txt"
SYSTEM_PROMPT = _PROMPT_PATH.read_text(encoding="utf-8").strip()


def _text(value) -> str | None:
    if not isinstance(value, str):
        return None
    clean = value.strip()
    return clean or None


def _decimal(value) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    raw = str(value).replace(" ", "").replace("\u00a0", "").strip()
    raw = (
        raw.replace(".", "")
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", raw)
        else raw.replace(",", ".")
    )
    try:
        result = Decimal(raw)
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() and result > 0 else None


def _phone_fallback(text: str) -> str | None:
    match = _PHONE_RE.search(text)
    if not match:
        return None
    digits = re.sub(r"\D", "", match.group(0))
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    return digits if len(digits) == 11 and digits.startswith("7") else None


async def parse_channel_request(text: str) -> ParsedChannelRequest | None:
    clean_text = text.strip()
    if not clean_text or not settings.DEEPSEEK_API_KEY:
        return None

    segmented = segment_request_text(clean_text)
    phone = _phone_fallback(clean_text)
    primary_masked = _PHONE_RE.sub("[PHONE]", segmented.primary)
    if segmented.additional:
        additional_masked = _PHONE_RE.sub("[PHONE]", segmented.additional)
        llm_text = f"ОСНОВНОЙ БЛОК:\n{primary_masked}\n\nДОПОЛНИТЕЛЬНЫЙ БЛОК:\n{additional_masked}"
    else:
        llm_text = primary_masked
    headers = {"Authorization": f"Bearer {settings.DEEPSEEK_API_KEY}"}
    body = {
        "model": "deepseek/deepseek-chat",
        "temperature": 0,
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
            choices = response.json().get("choices") or []
            if not choices:
                return None
            content = choices[0].get("message", {}).get("content", "")
            data = json.loads(content)
    except Exception as exc:
        logger.warning("Failed to parse channel request via LLM: %s", exc)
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

    parsed = ParsedChannelRequest(
        type=request_type,
        from_city=normalize_city_name(from_city) if from_city else None,
        to_city=normalize_city_name(to_city) if to_city else None,
        cargo_name=_text(data.get("cargo_name")),
        body_type=_text(data.get("body_type")),
        vehicle_type=_text(data.get("vehicle_type")),
        weight_t=_decimal(data.get("weight_t")),
        cargo_date=_text(data.get("cargo_date")),
        rate_type=rate_type,
        rate_value=_decimal(data.get("rate_value")),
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
        additional = _PHONE_RE.sub("", segmented.additional).strip()
        parsed = replace(parsed, additional_routes=additional or None)
    parsed = apply_primary_only_policy(parsed, segmented)
    parsed = apply_fallbacks(parsed, segmented.primary)
    return replace(parsed, contact_name=parsed.contact_name or contact_name(clean_text))
