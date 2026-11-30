import logging
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from services.channel.dto import ChannelRequestItem, ParsedChannelRequest
from services.distance import get_road_distance_km

logger = logging.getLogger("max-bot.channel.metrics")


@dataclass(frozen=True)
class ChannelRequestMetrics:
    distance_km: int | None
    is_distance_approx: bool
    total_rate: Decimal | None
    rate_per_km: Decimal | None


def _round_rub(value: Decimal) -> Decimal:
    return value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


async def calculate_request_metrics(
    parsed: ParsedChannelRequest | ChannelRequestItem,
) -> ChannelRequestMetrics:
    distance_km: int | None = None
    is_distance_approx = False
    if parsed.from_city and parsed.to_city:
        try:
            distance = await get_road_distance_km(parsed.from_city, parsed.to_city)
            if distance:
                distance_km, is_distance_approx = distance
        except Exception:
            logger.exception("Failed to calculate distance for channel request")

    total_rate: Decimal | None = None
    rate_per_km: Decimal | None = None
    rate = parsed.rate_value

    if rate is not None and parsed.rate_type == "total":
        total_rate = rate
    elif rate is not None and parsed.rate_type == "per_ton" and parsed.weight_t is not None:
        total_rate = rate * parsed.weight_t
    elif rate is not None and parsed.rate_type == "per_km":
        rate_per_km = _round_rub(rate)
        if distance_km:
            total_rate = rate * distance_km

    if total_rate is not None and distance_km:
        rate_per_km = _round_rub(total_rate / distance_km)

    return ChannelRequestMetrics(
        distance_km=distance_km,
        is_distance_approx=is_distance_approx,
        total_rate=total_rate,
        rate_per_km=rate_per_km,
    )
