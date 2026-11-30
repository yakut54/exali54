import re

from services.channel.dto import ParsedChannelRequest
from services.channel.validation import mask_phones


def _tokens(value: str) -> set[str]:
    return set(re.findall(r"[a-zа-яё0-9]+", value.lower()))


def _structured_values(parsed: ParsedChannelRequest) -> list[str]:
    values = (
        parsed.from_city,
        parsed.to_city,
        parsed.from_region,
        parsed.to_region,
        parsed.cargo_name,
        parsed.body_type,
        parsed.vehicle_type,
        parsed.cargo_date,
        parsed.loading_type,
        parsed.unloading_type,
        parsed.documents,
        parsed.payment_terms,
        parsed.load_type,
        parsed.vehicle_requirements,
        parsed.vehicle_dimensions,
        parsed.contact_name,
    )
    return [value.strip().lower() for value in values if value and len(value.strip()) >= 3]


def sanitize_details(details: str | None, parsed: ParsedChannelRequest) -> str | None:
    if not details:
        return None
    clean = details.strip()
    if parsed.additional_routes:
        clean = re.sub(re.escape(parsed.additional_routes), "", clean, flags=re.I)
    clauses = re.split(r"(?<=[.!?])\s+|[,;\n]+", clean)
    values = _structured_values(parsed)
    additional_tokens = _tokens(parsed.additional_routes or "")
    kept = []
    for clause in clauses:
        item = " ".join(clause.split()).strip(" .")
        if not item:
            continue
        lowered = item.lower()
        if mask_phones(item) != item:
            continue
        if re.search(r"(?i)\b(?:свободн[аы]\s*2|дополнительный\s+маршрут|2\))\b", item):
            continue
        item_tokens = _tokens(item)
        if additional_tokens and item_tokens and len(item_tokens & additional_tokens) / len(item_tokens) >= 0.5:
            continue
        if any(value in lowered for value in values):
            continue
        kept.append(item)
    return ". ".join(kept)[:1000] or None
