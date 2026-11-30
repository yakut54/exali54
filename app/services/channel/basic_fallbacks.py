import re

_DIMENSION_RE = re.compile(
    r"\d+(?:[.,]\d+)?\s*[x×*]\s*\d+(?:[.,]\d+)?(?:\s*[x×*]\s*\d+(?:[.,]\d+)?)?",
    re.I,
)
_DATE_RE = re.compile(r"(?i)\b(?:погрузка\s+от\s+|с\s*)?\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?\b")
_MONTH_DATE_RE = re.compile(
    r"(?i)\b\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)\b"
)


def _clean(value: str) -> str:
    return " ".join(value.split())


def load_type(text: str) -> str | None:
    lowered = text.lower()
    patterns = (
        ("догруз", r"\bдогруз\w*"),
        ("по полной", r"\bпо\s+полной\b"),
        ("по норме", r"\bпо\s+норме\b"),
        ("свободный тоннаж", r"\b(?:тоннаж\s+свободн\w*|свободн\w*\s+тоннаж)\b"),
        ("без ограничений", r"\bбез\s+ограничений\b"),
    )
    return next((label for label, pattern in patterns if re.search(pattern, lowered)), None)


def normalize_cargo_date(value: str | None, context: str = "") -> str | None:
    clean = _clean(value or "")
    if not clean:
        return None
    if re.search(r"\d\s*[x×*]\s*\d", clean, re.I):
        return None
    key = clean.replace(",", ".").lower()
    for dimensions in _DIMENSION_RE.findall(context):
        numbers = re.findall(r"\d+(?:[.,]\d+)?", dimensions)
        if key in {number.replace(",", ".") for number in numbers}:
            return None
    if _DATE_RE.fullmatch(clean) or _MONTH_DATE_RE.fullmatch(clean):
        return clean
    if clean.lower() in {"сегодня", "завтра", "послезавтра"}:
        return clean
    return None


def cargo_date(text: str) -> str | None:
    without_dimensions = _DIMENSION_RE.sub(" ", text)
    match = _DATE_RE.search(without_dimensions)
    if match:
        value = _clean(match.group(0))
        return re.sub(r"(?i)^с\s+", "", value)
    match = _MONTH_DATE_RE.search(without_dimensions)
    if match:
        return _clean(match.group(0))
    match = re.search(r"(?i)\b(?:сегодня|завтра|послезавтра)\b", without_dimensions)
    return _clean(match.group(0)) if match else None


def body_type(text: str) -> str | None:
    lowered = text.lower()
    patterns = (
        ("реф", r"\b(?:реф|рефрижератор)\w*"),
        ("изотерм", r"\bизотерм\w*"),
        ("шторка", r"\bшторк\w*"),
        ("тент", r"\bтент\w*"),
        ("борт", r"\bборт\w*"),
        ("фургон", r"\bфургон\w*"),
        ("трал", r"\bтрал\w*"),
        ("автовоз", r"\bавтовоз\w*"),
        ("зерновоз", r"\bзерновоз\w*"),
    )
    if re.search(r"\bсамосвал\w*", lowered) and "выгруз" not in lowered:
        return "самосвал"
    return next((label for label, pattern in patterns if re.search(pattern, lowered)), None)


def documents(text: str) -> str | None:
    lowered = text.lower()
    if "этрн" in lowered:
        return "ЭТРН"
    if "бумаж" in lowered and "ттн" in lowered:
        return "бумажные ТТН"
    if "без документов" in lowered:
        return "без документов"
    return None


def payment_terms(text: str) -> str | None:
    match = re.search(r"(?i)\bоплата\s*:?\s*([^.!?\n]+)", text)
    if match:
        return _clean(match.group(1))[:300] or None
    patterns = (
        r"по\s+факту[^.!?\n]*",
        r"в\s+течение[^.!?\n]*",
        r"\bдоговорн\w*\b",
        r"\bобсудим\b",
        r"\bнал(?:ичка)?\b",
        r"\bбез\s+НДС\b",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            return _clean(match.group(0))[:300]
    return None


def contact_name(text: str) -> str | None:
    match = re.search(r"(?i)(?:тел\.?|телефон)\s*:?[^\n,.]*[,.]?\s*([А-ЯЁ][а-яё]+)\s*\.?$", text.strip())
    return match.group(1) if match else None
