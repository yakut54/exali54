import json
from dataclasses import asdict

from services.channel.dto import ParsedChannelRequest
from services.channel.metrics import ChannelRequestMetrics


def pending_payload(
    raw_text: str,
    parsed: ParsedChannelRequest,
    formatted_text: str,
    metrics: ChannelRequestMetrics,
    attachments: list[dict],
) -> dict:
    return {
        "raw_text": raw_text,
        "parsed_data": json.loads(json.dumps(asdict(parsed), ensure_ascii=False, default=str)),
        "formatted_text": formatted_text,
        "type": parsed.type,
        "distance_km": metrics.distance_km,
        "is_distance_approx": metrics.is_distance_approx,
        "rate_per_km": str(metrics.rate_per_km) if metrics.rate_per_km is not None else None,
        "attachments": attachments,
    }
