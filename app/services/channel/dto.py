from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class ChannelRequestItem:
    type: str | None
    from_city: str | None
    to_city: str | None
    cargo_name: str | None
    body_type: str | None
    vehicle_type: str | None
    weight_t: Decimal | None
    cargo_date: str | None
    rate_type: str | None
    rate_value: Decimal | None
    vat: bool | None
    details: str | None
    loading_type: str | None = None
    unloading_type: str | None = None
    documents: str | None = None
    payment_terms: str | None = None
    load_type: str | None = None
    vehicle_requirements: str | None = None
    vehicle_dimensions: str | None = None
    from_region: str | None = None
    to_region: str | None = None


@dataclass(frozen=True)
class ParsedChannelRequest:
    type: str | None
    from_city: str | None
    to_city: str | None
    cargo_name: str | None
    body_type: str | None
    vehicle_type: str | None
    weight_t: Decimal | None
    cargo_date: str | None
    rate_type: str | None
    rate_value: Decimal | None
    vat: bool | None
    phone: str | None
    details: str | None
    loading_type: str | None = None
    unloading_type: str | None = None
    documents: str | None = None
    payment_terms: str | None = None
    load_type: str | None = None
    vehicle_requirements: str | None = None
    vehicle_dimensions: str | None = None
    additional_routes: str | None = None
    contact_name: str | None = None
    additional_items: tuple[ChannelRequestItem, ...] = ()
    from_region: str | None = None
    to_region: str | None = None
