import re
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from services.channel.dto import ParsedChannelRequest


@dataclass(frozen=True)
class SegmentedRequestText:
    primary: str
    additional: str | None
    full: str


_ADDITIONAL_MARKER = re.compile(
    r"(?i)(?<!\w)(?:дополнительный\s+маршрут|свободн[аы]\s*2|свободен\s*2|2\))\s*:?\s*"
)
_COMMON_FOOTER = re.compile(
    r"(?i)(?<!\w)(?:Рассмотрю|Негабарит|Оплата|Тел\.?|Телефон|Звоните)\b"
)


def segment_request_text(text: str) -> SegmentedRequestText:
    clean = text.strip()
    marker = _ADDITIONAL_MARKER.search(clean)
    if not marker:
        return SegmentedRequestText(primary=clean, additional=None, full=clean)

    before = clean[: marker.start()].strip()
    after = clean[marker.start() :].strip()
    footer_match = _COMMON_FOOTER.search(after)
    if footer_match:
        additional = after[: footer_match.start()].strip()
        footer = after[footer_match.start() :].strip()
    else:
        additional = after
        footer = ""
    primary = "\n".join(part for part in (before, footer) if part)
    return SegmentedRequestText(primary=primary, additional=additional or None, full=clean)


def _normalized(value: str) -> str:
    return re.sub(r"[^a-zа-яё0-9]+", " ", value.lower().replace("×", "x")).strip()


def _present(text: str, value: str) -> bool:
    needle = _normalized(value)
    return bool(needle and needle in _normalized(text))


def apply_primary_only_policy(
    parsed: ParsedChannelRequest,
    segmented: SegmentedRequestText,
) -> ParsedChannelRequest:
    if not segmented.additional:
        return parsed
    text_fields = (
        "from_city",
        "to_city",
        "from_region",
        "to_region",
        "cargo_name",
        "body_type",
        "vehicle_type",
        "cargo_date",
        "loading_type",
        "unloading_type",
        "documents",
        "payment_terms",
        "load_type",
        "vehicle_requirements",
        "vehicle_dimensions",
    )
    updates: dict[str, Any] = {}
    for field in text_fields:
        value = getattr(parsed, field)
        if value and not _present(segmented.primary, value):
            updates[field] = None
    for field in ("weight_t", "rate_value"):
        number: Decimal | None = getattr(parsed, field)
        if number is not None and not _present(segmented.primary, format(number, "f")):
            updates[field] = None
    return replace(parsed, **updates)
