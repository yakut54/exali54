from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class Route:
    from_city: str | None
    to_city: str | None
    distance_km: int | None = None

    @property
    def is_complete(self) -> bool:
        return bool(self.from_city and self.to_city)


@dataclass(frozen=True)
class Rate:
    amount: Decimal | None = None
    rate_type: str = "total"  # total | per_ton | per_km
    vat: bool | None = None

    @property
    def is_present(self) -> bool:
        return self.amount is not None


@dataclass(frozen=True)
class Cargo:
    weight_t: Decimal | None = None
    name: str | None = None
    body_type: str | None = None
    date: str | None = None


@dataclass(frozen=True)
class ParsedOrder:
    from_city: str | None
    to_city: str | None
    weight_t: Decimal | None
    client_rate: Decimal | None
    client_vat: bool | None
    carrier_rate: Decimal | None = None
    carrier_vat: bool | None = None
    client_alt_rate: Decimal | None = None
    client_alt_vat: bool | None = None
    deadhead_km: Decimal | None = None
    calc_mode: str = "margin"
    is_cash: bool = False
    distance_km: int | None = None
    client_rate_type: str = "total"
    cargo_name: str | None = None
    body_type: str | None = None
    cargo_date: str | None = None
    target_profit: Decimal | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def route(self) -> Route:
        return Route(self.from_city, self.to_city, self.distance_km)

    @property
    def cargo(self) -> Cargo:
        return Cargo(self.weight_t, self.cargo_name, self.body_type, self.cargo_date)
