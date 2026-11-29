import re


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


def cargo_date(text: str) -> str | None:
    match = re.search(r"(?i)\b(?:погрузка\s+от\s+|с\s*)?\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?\b", text)
    if match:
        value = _clean(match.group(0))
        return re.sub(r"(?i)^с\s+", "", value)
    match = re.search(r"(?i)\b(?:сегодня|завтра|послезавтра)\b", text)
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
