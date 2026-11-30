from config import settings
from services.channel.basic_fallbacks import normalize_cargo_date
from services.channel.dto import ChannelRequestItem
from services.channel.numbers import parse_decimal
from services.cities_dict import normalize_city_name


def _text(value) -> str | None:
    if not isinstance(value, str):
        return None
    clean = value.strip()
    if not clean or len(clean) > settings.MAX_FIELD_LENGTH or "\x00" in clean:
        return None
    return clean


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
    raw_items = data.get("additional_items") or []
    if not isinstance(raw_items, list):
        return ()
    for raw in raw_items[: settings.MAX_ADDITIONAL_ITEMS]:
        item = item_from_data(raw, default_type)
        if item is not None:
            items.append(item)
    return tuple(items)


def item_from_data(data: dict, default_type: str | None) -> ChannelRequestItem | None:
    if not isinstance(data, dict):
        return None
    from_city = _text(data.get("from_city"))
    to_city = _text(data.get("to_city"))
    rate_type = data.get("rate_type") if data.get("rate_type") in ("total", "per_ton", "per_km") else None
    rate_value = parse_decimal(data.get("rate_value"))
    if rate_type in ("per_ton", "per_km") and rate_value is not None and rate_value > settings.MAX_UNIT_RATE:
        rate_value = None
    date_context = " ".join(
        str(data.get(key) or "") for key in ("vehicle_dimensions", "details", "additional_routes")
    )
    item = ChannelRequestItem(
        type=data.get("type") if data.get("type") in ("cargo", "transport") else default_type,
        from_city=normalize_city_name(from_city) if from_city else None,
        to_city=normalize_city_name(to_city) if to_city else None,
        cargo_name=_text(data.get("cargo_name")),
        body_type=_text(data.get("body_type")),
        vehicle_type=_text(data.get("vehicle_type")),
        weight_t=parse_decimal(data.get("weight_t"), maximum=settings.MAX_WEIGHT_T),
        cargo_date=normalize_cargo_date(_text(data.get("cargo_date")), date_context),
        rate_type=rate_type,
        rate_value=rate_value,
        vat=data.get("vat") if isinstance(data.get("vat"), bool) else None,
        details=_text(data.get("details")),
        loading_type=_text(data.get("loading_type")),
        unloading_type=_text(data.get("unloading_type")),
        documents=_text(data.get("documents")),
        payment_terms=_text(data.get("payment_terms")),
        load_type=_text(data.get("load_type")),
        vehicle_requirements=_text(data.get("vehicle_requirements")),
        vehicle_dimensions=_text(data.get("vehicle_dimensions")),
        from_region=_text(data.get("from_region")),
        to_region=_text(data.get("to_region")),
    )
    return item if has_content(item) else None
