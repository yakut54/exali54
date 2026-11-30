import re
from dataclasses import dataclass

from services.channel.dto import ParsedChannelRequest

PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?\s*7|8)?[\s\-()]*9\d{2}[\s\-()]*\d{3}[\s\-()]*\d{2}[\s\-()]*\d{2}(?!\d)"
)


@dataclass(frozen=True)
class ChannelRequestValidation:
    ok: bool
    phone: str | None
    missing_type: bool
    missing_phone: bool
    missing_content: bool
    parse_failed: bool
    message: str | None


def normalize_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    elif len(digits) == 10 and digits.startswith("9"):
        digits = "7" + digits
    if len(digits) != 11 or not digits.startswith("7"):
        return None
    return digits


def extract_phone(text: str) -> str | None:
    match = PHONE_RE.search(text)
    return normalize_phone(match.group(0)) if match else None


def mask_phones(text: str) -> str:
    return PHONE_RE.sub("[PHONE]", text)


def format_phone(digits: str | None) -> str | None:
    if not digits:
        return None
    return f"+7 {digits[1:4]} {digits[4:7]}-{digits[7:9]}-{digits[9:11]}"


def _has_content(parsed: ParsedChannelRequest) -> bool:
    return any(
        (
            parsed.from_city,
            parsed.to_city,
            parsed.cargo_name,
            parsed.body_type,
            parsed.vehicle_type,
            parsed.weight_t,
            parsed.cargo_date,
            parsed.rate_value,
            parsed.details,
            parsed.load_type,
            parsed.vehicle_requirements,
            parsed.vehicle_dimensions,
            parsed.additional_routes,
        )
    )


def validate_channel_request(parsed: ParsedChannelRequest | None) -> ChannelRequestValidation:
    if parsed is None:
        return ChannelRequestValidation(
            ok=False,
            phone=None,
            missing_type=False,
            missing_phone=False,
            missing_content=True,
            parse_failed=True,
            message="Не смог разобрать заявку. Пришли её ещё раз, пожалуйста.",
        )

    phone = normalize_phone(parsed.phone)
    missing_type = parsed.type not in ("cargo", "transport")
    missing_phone = phone is None
    missing_content = not _has_content(parsed)

    if not any((missing_type, missing_phone, missing_content)):
        return ChannelRequestValidation(
            ok=True,
            phone=phone,
            missing_type=False,
            missing_phone=False,
            missing_content=False,
            parse_failed=False,
            message=None,
        )

    if missing_content:
        message = "Не хватает сути заявки. Опиши груз или машину и отправь сообщение ещё раз."
    elif missing_type:
        message = "Не понял, это груз или транспорт? Уточни, пожалуйста."
    else:
        message = "Остался телефон. Пришли его отдельно или отправь заявку заново целиком."

    return ChannelRequestValidation(
        ok=False,
        phone=phone,
        missing_type=missing_type,
        missing_phone=missing_phone,
        missing_content=missing_content,
        parse_failed=False,
        message=message,
    )
