from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

VAT_RATE_22 = Decimal("22")
VAT_DIVISOR = Decimal("122")
VAT_DIVISOR_22 = VAT_DIVISOR
VAT_DIVISOR_7 = Decimal("107")
VAT_DIVISOR_5 = Decimal("105")
HUNDRED = Decimal("100")
ONE = Decimal("1")
ZERO = Decimal("0")

PROFIT_TAX_OSNO = Decimal("0.25")
USN_6_RATE = Decimal("0.06")
USN_15_RATE = Decimal("0.15")
USN_MIN_TAX_RATE = Decimal("0.01")

PLATON_RATE_PER_KM = Decimal("5.19")
PLATON_FED_SHARE = Decimal("0.75")
TWO_PLACES = Decimal("0.01")

VAT_DEFAULT_MODES = ("osno_22", "usn_5_nds", "usn_7_nds", "usn_22_nds")


def _r2(val: Decimal) -> Decimal:
    return val.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def rate_breakdown_by_vat(amount: Decimal, is_vat_included: bool, distance_km: int | None) -> dict:
    no_vat = _r2(amount * HUNDRED / VAT_DIVISOR_22) if is_vat_included else amount
    with_vat = amount if is_vat_included else _r2(amount * VAT_DIVISOR_22 / HUNDRED)
    result = {"no_vat": no_vat, "with_vat": with_vat}
    if distance_km and distance_km > 0:
        result["no_vat_per_km"] = (no_vat / Decimal(distance_km)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        result["with_vat_per_km"] = (with_vat / Decimal(distance_km)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return result


def _client_vat_share(client_vat: bool) -> Decimal:
    """Доля выделенного НДС 22% в ставке клиента (0, если НДС в ставке нет)."""
    return VAT_RATE_22 / VAT_DIVISOR_22 if client_vat else ZERO


def usn_stop_price(tax_mode: str, carrier_rate: Decimal, client_vat: bool, carrier_vat: bool = False) -> Decimal:
    """Минимальная ставка клиента с нулевой прибылью для режимов УСН (база УСН очищена от НДС)."""
    vs = _client_vat_share(client_vat)
    net_share = ONE - vs

    if tax_mode == "usn_6":
        return carrier_rate / (net_share * (ONE - USN_6_RATE))

    if tax_mode == "usn_6_agent":
        return carrier_rate

    if tax_mode == "usn_15":
        k15 = ONE - USN_15_RATE
        by_profit_tax = (carrier_rate * k15) / (net_share * k15 - vs)
        by_min_tax = carrier_rate / (net_share * (ONE - USN_MIN_TAX_RATE))
        return max(by_profit_tax, by_min_tax)

    if tax_mode in ("usn_5_nds", "usn_7_nds"):
        divisor = VAT_DIVISOR_5 if tax_mode == "usn_5_nds" else VAT_DIVISOR_7
        target_rev_net = carrier_rate / (ONE - USN_6_RATE)
        return target_rev_net * divisor / HUNDRED

    if tax_mode == "usn_22_nds":
        cost_net = (carrier_rate * HUNDRED / VAT_DIVISOR_22) if carrier_vat else carrier_rate
        vat_in = (carrier_rate - cost_net) if carrier_vat else ZERO
        # Когда исходящий НДС >= входящего: C - P - (C*22/122 - vat_in) - (C*100/122)*0.06 = 0
        # => (C*100/122) * 0.94 = P - vat_in
        c_with_deduction = max(ZERO, carrier_rate - vat_in) * VAT_DIVISOR_22 / (HUNDRED * (ONE - USN_6_RATE))
        # Когда исходящий НДС < входящего (НДС к уплате = 0, возмещение не учитываем в марже):
        # C - P - (C*100/122)*0.06 = 0 => C * (1 - 6/122) = P
        c_zero_vat = carrier_rate * VAT_DIVISOR_22 / (VAT_DIVISOR_22 - HUNDRED * USN_6_RATE)
        return min(c_with_deduction, c_zero_vat)

    raise ValueError(f"Неизвестный налоговый режим УСН: {tax_mode}")


def usn_max_carrier_rate(
    tax_mode: str,
    client_rate: Decimal,
    client_vat: bool,
    carrier_vat: bool = False,
) -> Decimal:
    """Обратная задача: максимальная ставка перевозчика при нулевой прибыли."""
    vs = _client_vat_share(client_vat)
    net_share = ONE - vs

    if tax_mode == "usn_6":
        return client_rate * net_share * (ONE - USN_6_RATE)

    if tax_mode == "usn_6_agent":
        return client_rate

    if tax_mode == "usn_15":
        k15 = ONE - USN_15_RATE
        by_profit_tax = client_rate * (net_share * k15 - vs) / k15
        by_min_tax = client_rate * net_share * (ONE - USN_MIN_TAX_RATE)
        return min(by_profit_tax, by_min_tax)

    if tax_mode in ("usn_5_nds", "usn_7_nds"):
        divisor = VAT_DIVISOR_5 if tax_mode == "usn_5_nds" else VAT_DIVISOR_7
        rev_net = client_rate * HUNDRED / divisor
        return rev_net * (ONE - USN_6_RATE)

    if tax_mode == "usn_22_nds":
        rev_net = client_rate * HUNDRED / VAT_DIVISOR_22
        vat_out = client_rate - rev_net
        tax = rev_net * USN_6_RATE
        if carrier_vat:
            return max(ZERO, (client_rate - vat_out - tax) * VAT_DIVISOR_22 / HUNDRED)
        return max(ZERO, client_rate - vat_out - tax)

    raise ValueError(f"Неизвестный налоговый режим УСН: {tax_mode}")


@dataclass(frozen=True)
class CalcResult:
    tax_mode: str
    client_rate: Decimal
    carrier_rate: Decimal
    vat_to_pay: Decimal
    income_tax: Decimal
    total_taxes: Decimal
    net_profit: Decimal
    margin_pct: Decimal
    stop_price: Decimal
    carrier_with_vat_eq: Decimal | None
    platon_hint: Decimal | None
    warning: str | None


def calculate_margin(
    tax_mode: str,
    client_rate: Decimal,
    carrier_rate: Decimal,
    client_vat: bool = False,
    carrier_vat: bool = False,
    weight_t: Decimal | None = None,
    deadhead_km: Decimal | None = None,
    route_km: int | None = None,
) -> CalcResult:
    if client_rate <= 0 or carrier_rate < 0:
        raise ValueError("Ставка клиента должна быть больше нуля, ставка перевозчика — не меньше нуля.")

    warning: str | None = None
    vat_to_pay = ZERO
    income_tax = ZERO
    carrier_eq: Decimal | None = None

    if tax_mode == "osno_22":
        rev_net = client_rate * HUNDRED / VAT_DIVISOR_22
        vat_out = client_rate - rev_net
        cost_net = (carrier_rate * HUNDRED / VAT_DIVISOR_22) if carrier_vat else carrier_rate
        vat_in = (carrier_rate - cost_net) if carrier_vat else ZERO

        if not client_vat:
            warning = "На ОСНО НДС 22% выделяется из ставки клиента — проверь условия договора."
        if not carrier_vat:
            carrier_eq = _r2(carrier_rate * VAT_DIVISOR_22 / HUNDRED)

        vat_to_pay = max(ZERO, vat_out - vat_in)
        income_tax = max(ZERO, (rev_net - cost_net) * PROFIT_TAX_OSNO)
        target_rev_net = cost_net + max(ZERO, vat_in - vat_out)
        stop_price = target_rev_net * VAT_DIVISOR_22 / HUNDRED

    elif tax_mode == "usn_22_nds":
        rev_net = client_rate * HUNDRED / VAT_DIVISOR_22
        vat_out = client_rate - rev_net
        cost_net = (carrier_rate * HUNDRED / VAT_DIVISOR_22) if carrier_vat else carrier_rate
        vat_in = (carrier_rate - cost_net) if carrier_vat else ZERO

        if not client_vat:
            warning = "На режиме УСН + НДС 22% налог выделяется из ставки клиента."
        if not carrier_vat:
            carrier_eq = _r2(carrier_rate * VAT_DIVISOR_22 / HUNDRED)

        vat_to_pay = max(ZERO, vat_out - vat_in)
        income_tax = rev_net * USN_6_RATE
        stop_price = usn_stop_price(tax_mode, carrier_rate, client_vat, carrier_vat)

    elif tax_mode in ("usn_5_nds", "usn_7_nds"):
        divisor = VAT_DIVISOR_5 if tax_mode == "usn_5_nds" else VAT_DIVISOR_7
        rate_label = "5%" if tax_mode == "usn_5_nds" else "7%"
        rev_net = client_rate * HUNDRED / divisor
        vat_to_pay = client_rate - rev_net
        income_tax = rev_net * USN_6_RATE
        if not client_vat:
            warning = f"В ставке клиента учтён НДС {rate_label} по режиму УСН (без вычета входящего)."
        stop_price = usn_stop_price(tax_mode, carrier_rate, client_vat)

    elif tax_mode == "usn_6":
        if client_vat:
            vat_to_pay = client_rate * VAT_RATE_22 / VAT_DIVISOR_22
            warning = "НДС 22% по сч.-фактуре (п. 5 ст. 173 НК РФ) уплачивается без вычета, но не входит в доход УСН."
        rev_net = client_rate - vat_to_pay
        income_tax = rev_net * USN_6_RATE
        stop_price = usn_stop_price(tax_mode, carrier_rate, client_vat)

    elif tax_mode == "usn_6_agent":
        agent_fee_gross = max(ZERO, client_rate - carrier_rate)
        if client_vat:
            vat_to_pay = agent_fee_gross * VAT_RATE_22 / VAT_DIVISOR_22
            warning = "Агентский режим: НДС 22% и УСН 6% рассчитаны только с агентского вознаграждения."
        agent_fee_net = agent_fee_gross - vat_to_pay
        income_tax = agent_fee_net * USN_6_RATE
        stop_price = usn_stop_price(tax_mode, carrier_rate, client_vat)

    elif tax_mode == "usn_15":
        if client_vat:
            vat_to_pay = client_rate * VAT_RATE_22 / VAT_DIVISOR_22
            warning = "НДС 22% по сч.-фактуре (п. 5 ст. 173 НК РФ) уплачивается без вычета, но не входит в доход УСН."
        rev_net = client_rate - vat_to_pay
        tax_15 = max(ZERO, rev_net - carrier_rate) * USN_15_RATE
        tax_min = rev_net * USN_MIN_TAX_RATE
        income_tax = max(tax_15, tax_min)
        stop_price = usn_stop_price(tax_mode, carrier_rate, client_vat)

    else:
        raise ValueError(f"Неизвестный налоговый режим: {tax_mode}")

    total_taxes = vat_to_pay + income_tax
    net_profit = client_rate - carrier_rate - total_taxes
    margin_pct = (net_profit / client_rate) * HUNDRED

    platon_hint: Decimal | None = None
    if weight_t is not None and weight_t >= Decimal("12"):
        total_km = Decimal(route_km or 0) + (deadhead_km or ZERO)
        if total_km > 0:
            platon_hint = _r2(total_km * PLATON_FED_SHARE * PLATON_RATE_PER_KM)

    return CalcResult(
        tax_mode=tax_mode,
        client_rate=_r2(client_rate),
        carrier_rate=_r2(carrier_rate),
        vat_to_pay=_r2(vat_to_pay),
        income_tax=_r2(income_tax),
        total_taxes=_r2(total_taxes),
        net_profit=_r2(net_profit),
        margin_pct=_r2(margin_pct),
        stop_price=_r2(stop_price),
        carrier_with_vat_eq=carrier_eq,
        platon_hint=platon_hint,
        warning=warning,
    )
