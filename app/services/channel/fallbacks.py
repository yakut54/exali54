from dataclasses import replace

from services.channel.basic_fallbacks import (
    body_type,
    cargo_date,
    contact_name,
    documents,
    load_type,
    payment_terms,
)
from services.channel.details_sanitizer import sanitize_details
from services.channel.dto import ParsedChannelRequest
from services.channel.logistics_fallbacks import (
    additional_routes,
    loading_type,
    unloading_type,
    vehicle_dimensions,
    vehicle_requirements,
)


def apply_fallbacks(parsed: ParsedChannelRequest, raw_text: str) -> ParsedChannelRequest:
    result = replace(
        parsed,
        cargo_date=parsed.cargo_date or cargo_date(raw_text),
        body_type=parsed.body_type or body_type(raw_text),
        loading_type=parsed.loading_type or loading_type(raw_text),
        unloading_type=parsed.unloading_type or unloading_type(raw_text),
        documents=parsed.documents or documents(raw_text),
        payment_terms=parsed.payment_terms or payment_terms(raw_text),
        load_type=parsed.load_type or load_type(raw_text),
        vehicle_requirements=parsed.vehicle_requirements or vehicle_requirements(raw_text),
        vehicle_dimensions=parsed.vehicle_dimensions or vehicle_dimensions(raw_text),
        additional_routes=parsed.additional_routes or additional_routes(raw_text),
        contact_name=parsed.contact_name or contact_name(raw_text),
    )
    return replace(result, details=sanitize_details(result.details, result))
