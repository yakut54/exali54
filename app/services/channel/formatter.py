import re
from decimal import Decimal

from services.channel.additional_formatter import format_additional_items
from services.channel.dto import ParsedChannelRequest
from services.channel.metrics import ChannelRequestMetrics
from services.channel.rate_formatter import rate_lines
from services.channel.validation import format_phone


def _weight(value: Decimal) -> str:
    return f"{value:g}"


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


def _safe_block(value: str, limit: int = 1500) -> str:
    raw_blocks = re.split(
        r"\n\s*\n|(?=(?i:дополнительный\s+маршрут|свободн[аы]\s*\d+|свободен\s*\d+|\d+\)))",
        value,
    )
    formatted = []
    for block in raw_blocks:
        block = re.sub(
            r"(?i)\s+(?=(?:погрузка|выгрузка|документы|оплата|габариты|бумажные|манита|кун|только|негабарит|рассмотрю)\b)",
            "\n",
            block,
        )
        lines = []
        for raw_line in block.splitlines():
            for part in re.split(r"(?<=[.!?])\s+", raw_line):
                if part.strip():
                    lines.append(_safe(part))
        if lines:
            formatted.append("\n".join(lines))
    return "\n\n".join(formatted)[:limit]


def format_channel_request(
    parsed: ParsedChannelRequest,
    metrics: ChannelRequestMetrics,
    phone: str | None,
    additional_metrics: tuple[ChannelRequestMetrics, ...] = (),
) -> str:
    if parsed.type == "transport":
        lines = ["**🚗 ТРАНСПОРТ**", ""]
        if parsed.from_city:
            lines.append(f"📍 Находится: {_safe(_location(parsed.from_city, parsed.from_region))}")
        if parsed.to_city:
            lines.append(f"➡️ Готов ехать: {_safe(_location(parsed.to_city, parsed.to_region))}")
        if metrics.distance_km:
            approx = "≈ " if metrics.is_distance_approx else ""
            lines.append(f"🛣 Расстояние: **{approx}{metrics.distance_km} км**")
        if parsed.vehicle_type:
            lines.append(f"🚚 Машина: {_safe(parsed.vehicle_type)}")
        if parsed.weight_t is not None:
            lines.append(f"⚖️ Тоннаж: {_weight(parsed.weight_t)} т")
        if parsed.body_type:
            lines.append(f"📐 Кузов: {_safe(parsed.body_type)}")
        if parsed.vehicle_dimensions:
            lines.append(f"📏 Габариты: {_safe(parsed.vehicle_dimensions)}")
        if parsed.loading_type:
            lines.append(f"⬆️ Погрузка: {_safe(parsed.loading_type)}")
        if parsed.unloading_type:
            label = "⬇️ Выгрузка" if parsed.unloading_type.lower() == "выгрузка" else f"⬇️ Выгрузка: {_safe(parsed.unloading_type)}"
            lines.append(label)
        if parsed.load_type:
            lines.append(f"🔄 Режим: {_safe(parsed.load_type)}")
        if parsed.cargo_date:
            lines.append(f"📅 Дата: {_safe(parsed.cargo_date)}")
        if parsed.vehicle_requirements:
            lines.append(f"🚛 Требования: {_safe(parsed.vehicle_requirements)}")
        if parsed.documents:
            lines.append(f"📄 Документы: {_safe(parsed.documents)}")
        if parsed.payment_terms:
            lines.append(f"💳 Оплата: {_safe(parsed.payment_terms)}")
    else:
        lines = ["**🚚 ГРУЗ**", ""]
        if parsed.from_city and parsed.to_city:
            route = f"{_safe(_location(parsed.from_city, parsed.from_region))} → {_safe(_location(parsed.to_city, parsed.to_region))}"
            if metrics.distance_km:
                approx = "≈ " if metrics.is_distance_approx else ""
                route += f" (**{approx}{metrics.distance_km} км**)"
            lines.append(f"📍 Маршрут: {route}")
        elif parsed.from_city:
            lines.append(f"📍 Погрузка: {_safe(_location(parsed.from_city, parsed.from_region))}")
        elif parsed.to_city:
            lines.append(f"📍 Выгрузка: {_safe(_location(parsed.to_city, parsed.to_region))}")
        if parsed.cargo_name:
            lines.append(f"📦 Груз: {_safe(parsed.cargo_name)}")
        if parsed.weight_t is not None:
            lines.append(f"⚖️ Тоннаж: {_weight(parsed.weight_t)} т")
        if parsed.body_type:
            lines.append(f"📐 Кузов: {_safe(parsed.body_type)}")
        if parsed.vehicle_dimensions:
            lines.append(f"📏 Габариты груза: {_safe(parsed.vehicle_dimensions)}")
        if parsed.cargo_date:
            lines.append(f"📅 Погрузка: {_safe(parsed.cargo_date)}")
        if parsed.load_type:
            lines.append(f"🔄 Режим: {_safe(parsed.load_type)}")
        if parsed.loading_type:
            lines.append(f"⬆️ Погрузка: {_safe(parsed.loading_type)}")
        if parsed.unloading_type:
            label = "⬇️ Выгрузка" if parsed.unloading_type.lower() == "выгрузка" else f"⬇️ Выгрузка: {_safe(parsed.unloading_type)}"
            lines.append(label)
        if parsed.documents:
            lines.append(f"📄 Документы: {_safe(parsed.documents)}")
        if parsed.payment_terms:
            lines.append(f"💳 Оплата: {_safe(parsed.payment_terms)}")
        if parsed.vehicle_requirements:
            lines.append(f"🚛 Требования к ТС: {_safe(parsed.vehicle_requirements)}")

    lines.extend(rate_lines(parsed, metrics))
    if parsed.details:
        lines.append(f"ℹ️ Детали: {_safe(parsed.details, limit=1000)}")
    if parsed.additional_items or parsed.additional_routes:
        lines.append("")
    if parsed.additional_items and additional_metrics:
        lines.append(
            "🧭 Доп. маршруты:\n\n"
            + format_additional_items(parsed.additional_items, additional_metrics)
        )
    elif parsed.additional_routes:
        lines.append(f"🧭 Доп. маршруты:\n\n{_safe_block(parsed.additional_routes)}")
    formatted_phone = format_phone(phone)
    if formatted_phone:
        lines.append("")
        contact = f" · {_safe(parsed.contact_name)}" if parsed.contact_name else ""
        lines.append(f"📞 Телефон: [{formatted_phone}](tel:{phone}){contact}")
    text = "\n".join(lines)
    return text if len(text) <= 4000 else text[:3997] + "..."
