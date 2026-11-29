from decimal import Decimal, ROUND_HALF_UP

from services.channel.metrics import ChannelRequestMetrics
from services.channel.dto import ParsedChannelRequest
from services.channel.validation import format_phone


def _money(value: Decimal) -> str:
    rounded = value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return f"{rounded:,.0f}".replace(",", " ")


def _weight(value: Decimal) -> str:
    return f"{value:g}"


def _safe(value: str, limit: int = 500) -> str:
    clean = " ".join(value.split())
    for char in ("\\", "*", "_", "~", "`", "[", "]", "+", ">"):
        clean = clean.replace(char, f"\\{char}")
    return clean[:limit]


def _rate_lines(parsed: ParsedChannelRequest, metrics: ChannelRequestMetrics) -> list[str]:
    if parsed.rate_value is None:
        return []
    vat = ""
    if parsed.vat is True:
        vat = " · с НДС"
    elif parsed.vat is False:
        vat = " · без НДС"

    if parsed.rate_type == "per_km":
        lines = [f"💰 Ставка: **{_money(parsed.rate_value)} ₽/км**{vat}"]
    elif parsed.rate_type == "per_ton":
        lines = [f"💰 Ставка: **{_money(parsed.rate_value)} ₽/т**{vat}"]
    else:
        lines = [f"💰 Ставка: **{_money(metrics.total_rate or parsed.rate_value)} ₽**{vat}"]

    if metrics.total_rate is not None and parsed.rate_type == "per_ton":
        lines.append(f"📊 Общая стоимость груза: **{_money(metrics.total_rate)} ₽**")
    elif metrics.total_rate is not None and parsed.rate_type == "per_km":
        lines.append(f"📊 Всего за рейс: **{_money(metrics.total_rate)} ₽**")
    if metrics.rate_per_km is not None and parsed.rate_type != "per_km":
        approx = "≈ " if metrics.is_distance_approx else ""
        label = "₽/км всего груза" if parsed.rate_type == "per_ton" else "₽/км"
        lines.append(f"🛣 {label}: **{approx}{_money(metrics.rate_per_km)} ₽**")
    return lines


def format_channel_request(
    parsed: ParsedChannelRequest,
    metrics: ChannelRequestMetrics,
    phone: str | None,
) -> str:
    if parsed.type == "transport":
        lines = ["**🚗 ТРАНСПОРТ**"]
        if parsed.from_city:
            lines.append(f"📍 Находится: {_safe(parsed.from_city)}")
        if parsed.to_city:
            lines.append(f"➡️ Готов ехать: {_safe(parsed.to_city)}")
        if metrics.distance_km:
            approx = "≈ " if metrics.is_distance_approx else ""
            lines.append(f"🛣 Расстояние: {approx}{metrics.distance_km} км")
        if parsed.vehicle_type:
            lines.append(f"🚚 Машина: {_safe(parsed.vehicle_type)}")
        if parsed.weight_t is not None:
            lines.append(f"⚖️ Тоннаж: {_weight(parsed.weight_t)} т")
        if parsed.body_type:
            lines.append(f"📐 Кузов: {_safe(parsed.body_type)}")
        if parsed.vehicle_dimensions:
            lines.append(f"📏 Габариты: {_safe(parsed.vehicle_dimensions)}")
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
        lines = ["**🚚 ГРУЗ**"]
        if parsed.from_city and parsed.to_city:
            route = f"{_safe(parsed.from_city)} → {_safe(parsed.to_city)}"
            if metrics.distance_km:
                approx = "≈ " if metrics.is_distance_approx else ""
                route += f" ({approx}{metrics.distance_km} км)"
            lines.append(f"📍 Маршрут: {route}")
        elif parsed.from_city:
            lines.append(f"📍 Погрузка: {_safe(parsed.from_city)}")
        elif parsed.to_city:
            lines.append(f"📍 Выгрузка: {_safe(parsed.to_city)}")
        if parsed.cargo_name:
            lines.append(f"📦 Груз: {_safe(parsed.cargo_name)}")
        if parsed.weight_t is not None:
            lines.append(f"⚖️ Тоннаж: {_weight(parsed.weight_t)} т")
        if parsed.body_type:
            lines.append(f"📐 Кузов: {_safe(parsed.body_type)}")
        if parsed.cargo_date:
            lines.append(f"📅 Погрузка: {_safe(parsed.cargo_date)}")
        if parsed.load_type:
            lines.append(f"🔄 Режим: {_safe(parsed.load_type)}")
        if parsed.loading_type:
            lines.append(f"⬆️ Погрузка: {_safe(parsed.loading_type)}")
        if parsed.unloading_type:
            lines.append(f"⬇️ Выгрузка: {_safe(parsed.unloading_type)}")
        if parsed.documents:
            lines.append(f"📄 Документы: {_safe(parsed.documents)}")
        if parsed.payment_terms:
            lines.append(f"💳 Оплата: {_safe(parsed.payment_terms)}")
        if parsed.vehicle_requirements:
            lines.append(f"🚛 Требования к ТС: {_safe(parsed.vehicle_requirements)}")

    if parsed.additional_routes:
        lines.append(f"🧭 Доп. маршруты: {_safe(parsed.additional_routes, limit=1500)}")
    lines.extend(_rate_lines(parsed, metrics))
    if parsed.details:
        lines.append(f"ℹ️ Детали: {_safe(parsed.details, limit=1000)}")
    formatted_phone = format_phone(phone)
    if formatted_phone:
        contact = f" · {_safe(parsed.contact_name)}" if parsed.contact_name else ""
        lines.append(f"📞 Телефон: [{formatted_phone}](tel:{phone}){contact}")
    text = "\n".join(lines)
    return text if len(text) <= 4000 else text[:3997] + "..."
