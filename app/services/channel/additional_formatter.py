from services.channel.dto import ChannelRequestItem
from services.channel.metrics import ChannelRequestMetrics
from services.channel.rate_formatter import rate_lines


def _location(city: str | None, region: str | None = None) -> str:
    if not city:
        return ""
    if region and region.lower() not in city.lower():
        return f"{city} ({region})"
    return city


def _safe(value: str, limit: int = 500) -> str:
    clean = " ".join(value.split())
    for char in ("\\", "*", "_", "~", "`", "[", "]", "+", ">"):
        clean = clean.replace(char, f"\\{char}")
    return clean[:limit]


def _item_lines(item: ChannelRequestItem, metrics: ChannelRequestMetrics, index: int) -> list[str]:
    title = "Доп. рейс" if item.type == "cargo" else "Доп. машина"
    lines = [f"**➕ {title} {index}**", ""]
    if item.type == "transport":
        if item.from_city:
            lines.append(f"📍 Находится: {_safe(_location(item.from_city, item.from_region))}")
        if item.to_city:
            lines.append(f"➡️ Готов ехать: {_safe(_location(item.to_city, item.to_region))}")
    else:
        route = " → ".join(
            _safe(_location(city, region))
            for city, region in ((item.from_city, item.from_region), (item.to_city, item.to_region))
            if city
        )
        if route:
            lines.append(f"📍 Маршрут: {route}")
    if metrics.distance_km:
        approx = "≈ " if metrics.is_distance_approx else ""
        lines.append(f"🛣 Расстояние: **{approx}{metrics.distance_km} км**")
    if item.cargo_name:
        lines.append(f"📦 Груз: {_safe(item.cargo_name)}")
    if item.vehicle_type:
        lines.append(f"🚚 Машина: {_safe(item.vehicle_type)}")
    if item.weight_t is not None:
        lines.append(f"⚖️ Тоннаж: {item.weight_t:g} т")
    if item.body_type:
        lines.append(f"📐 Кузов: {_safe(item.body_type)}")
    if item.vehicle_dimensions:
        label = "Габариты груза" if item.type == "cargo" else "Габариты"
        lines.append(f"📏 {label}: {_safe(item.vehicle_dimensions)}")
    if item.cargo_date:
        lines.append(f"📅 Дата: {_safe(item.cargo_date)}")
    if item.load_type:
        lines.append(f"🔄 Режим: {_safe(item.load_type)}")
    if item.loading_type:
        lines.append(f"⬆️ Погрузка: {_safe(item.loading_type)}")
    if item.unloading_type:
        lines.append(f"⬇️ Выгрузка: {_safe(item.unloading_type)}")
    if item.documents:
        lines.append(f"📄 Документы: {_safe(item.documents)}")
    if item.payment_terms:
        lines.append(f"💳 Оплата: {_safe(item.payment_terms)}")
    if item.vehicle_requirements:
        lines.append(f"🚛 Требования: {_safe(item.vehicle_requirements)}")
    lines.extend(rate_lines(item, metrics))
    if item.details:
        lines.append(f"ℹ️ Детали: {_safe(item.details, limit=700)}")
    return lines


def format_additional_items(
    items: tuple[ChannelRequestItem, ...],
    metrics: tuple[ChannelRequestMetrics, ...],
) -> str:
    blocks = [
        "\n".join(_item_lines(item, metric, index))
        for index, (item, metric) in enumerate(zip(items, metrics, strict=False), start=1)
    ]
    return "\n\n".join(blocks)
