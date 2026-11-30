import re
from decimal import Decimal, InvalidOperation

from services.channel.dto import ChannelRequestItem
from services.cities_dict import normalize_city_name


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


def has_content(item: ChannelRequestItem) -> bool:
    return any(
        (
            item.from_city,
            item.to_city,
            item.cargo_name,
            item.body_type,
            item.vehicle_type,
            item.weight_t,
            item.cargo_date,
            item.rate_value,
            item.details,
            item.loading_type,
            item.unloading_type,
            item.documents,
            item.payment_terms,
            item.load_type,
            item.vehicle_requirements,
            item.vehicle_dimensions,
        )
    )


def parse_additional_items(data: dict, default_type: str | None) -> tuple[ChannelRequestItem, ...]:
    items = []
    for raw in data.get("additional_items") or []:
        item = item_from_data(raw, default_type)
        if item is not None:
            items.append(item)
    return tuple(items)


def item_from_data(data: dict, default_type: str | None) -> ChannelRequestItem | None:
    if not isinstance(data, dict):
        return None
    from_city = _text(data.get("from_city"))
    to_city = _text(data.get("to_city"))
    item = ChannelRequestItem(
        type=data.get("type") if data.get("type") in ("cargo", "transport") else default_type,
        from_city=normalize_city_name(from_city) if from_city else None,
        to_city=normalize_city_name(to_city) if to_city else None,
        cargo_name=_text(data.get("cargo_name")),
        body_type=_text(data.get("body_type")),
        vehicle_type=_text(data.get("vehicle_type")),
        weight_t=_decimal(data.get("weight_t")),
        cargo_date=_text(data.get("cargo_date")),
        rate_type=data.get("rate_type") if data.get("rate_type") in ("total", "per_ton", "per_km") else None,
        rate_value=_decimal(data.get("rate_value")),
        vat=data.get("vat") if isinstance(data.get("vat"), bool) else None,
        details=_text(data.get("details")),
        loading_type=_text(data.get("loading_type")),
        unloading_type=_text(data.get("unloading_type")),
        documents=_text(data.get("documents")),
        payment_terms=_text(data.get("payment_terms")),
        load_type=_text(data.get("load_type")),
        vehicle_requirements=_text(data.get("vehicle_requirements")),
        vehicle_dimensions=_text(data.get("vehicle_dimensions")),
    )
    return item if has_content(item) else None
