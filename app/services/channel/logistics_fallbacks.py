import re


def _clean(value: str) -> str:
    return " ".join(value.split())


def _keywords(text: str, patterns: tuple[tuple[str, str], ...]) -> str | None:
    lowered = text.lower()
    found = [label for label, pattern in patterns if re.search(pattern, lowered)]
    return ", ".join(dict.fromkeys(found)) or None


def loading_type(text: str) -> str | None:
    return _keywords(
        text,
        (
            ("манита", r"\bманит\w*"),
            ("кун", r"\bкун\w*"),
            ("зерномет", r"\bзерномет\w*"),
            ("передняя загрузка", r"\bпередн\w*\s+загрузк\w*"),
            ("задняя загрузка", r"\bзадн\w*\s+загрузк\w*"),
            ("боковая загрузка", r"\bбоков\w*\s+загрузк\w*"),
            ("верхняя загрузка", r"\bверхн\w*\s+загрузк\w*"),
        ),
    )


def unloading_type(text: str) -> str | None:
    specific = _keywords(
        text,
        (
            ("задняя самосвальная", r"\bзадн\w*\s+самосвал\w*"),
            ("задняя выгрузка", r"\bзадн\w*\s+выгрузк\w*"),
            ("боковая выгрузка", r"\bбоков\w*\s+выгрузк\w*"),
            ("оба борта открываются", r"\bоб[ае]\s+борта\b"),
            ("разгрузка по спискам", r"\bразгрузк\w*\s+по\s+списк\w*"),
        ),
    )
    if specific:
        return specific
    return "выгрузка" if re.search(r"\bвыгрузк\w*", text, re.I) else None


def vehicle_requirements(text: str) -> str | None:
    return _keywords(
        text,
        (
            ("только сцепки", r"\bтолько\s+сцепк\w*"),
            ("негабарит не беру", r"\bнегабарит\s+не\s+бер\w*"),
            ("любые машины", r"\bлюб\w*\s+машин\w*"),
            ("высота до 3.5 м", r"\bвысот\w*\s+(?:до\s+)?3[.,]5\s*м"),
        ),
    )


def vehicle_dimensions(text: str) -> str | None:
    match = re.search(r"\d+(?:[.,]\d+)?\s*[x×*]\s*\d+(?:[.,]\d+)?\s*[x×*]\s*\d+(?:[.,]\d+)?\s*м?", text, re.I)
    if match:
        return _clean(match.group(0))
    match = re.search(r"\b\d+\s*м\s*[³3]\b", text, re.I)
    return _clean(match.group(0)) if match else None


def additional_routes(text: str) -> str | None:
    pattern = r"(?i)(?<!\w)(?:дополнительный\s+маршрут|свободн[аы]\s*2|свободен\s*2|2\))\s*:?\s*"
    match = re.search(pattern, text)
    if not match:
        return None
    block = text[match.start():]
    block = re.sub(r"(?i)\n*\s*(?:тел\.?|телефон)\s*:?.*$", "", block)
    return _clean(block)[:1500] or None
