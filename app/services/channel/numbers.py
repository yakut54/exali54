import re
from decimal import Decimal, DecimalException, InvalidOperation

from config import settings


def parse_decimal(value, *, maximum: int = settings.MAX_TOTAL_RATE) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    raw = str(value).replace(" ", "").replace("\u00a0", "").strip()
    if not raw or len(raw) > 32:
        return None
    raw = raw.replace(".", "") if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", raw) else raw.replace(",", ".")
    try:
        result = Decimal(raw)
    except (InvalidOperation, ValueError, DecimalException):
        return None
    if not result.is_finite() or result <= 0 or result > maximum:
        return None
    return result
