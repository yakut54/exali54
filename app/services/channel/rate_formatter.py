from decimal import Decimal, ROUND_HALF_UP

from services.channel.dto import ChannelRequestItem, ParsedChannelRequest
from services.channel.metrics import ChannelRequestMetrics


def _money(value: Decimal) -> str:
    rounded = value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return f"{rounded:,.0f}".replace(",", " ")


def rate_lines(
    parsed: ParsedChannelRequest | ChannelRequestItem,
    metrics: ChannelRequestMetrics,
) -> list[str]:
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
        lines.append(f"📊 Стоимость всего груза: **{_money(metrics.total_rate)} ₽**")
    elif metrics.total_rate is not None and parsed.rate_type == "per_km":
        lines.append(f"📊 Всего за рейс: **{_money(metrics.total_rate)} ₽**")
    if metrics.rate_per_km is not None and parsed.rate_type != "per_km":
        approx = "≈ " if metrics.is_distance_approx else ""
        label = "₽/км (весь груз)" if parsed.rate_type == "per_ton" else "₽/км"
        lines.append(f"🛣 {label}: **{approx}{_money(metrics.rate_per_km)} ₽**")
    return lines
