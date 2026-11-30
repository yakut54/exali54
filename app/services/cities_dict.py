import json
import re
from pathlib import Path

_DATA = Path(__file__).resolve().parent.parent / "data" / "ru_cities.json"
ALL_CITIES: set[str] = set(json.loads(_DATA.read_text(encoding="utf-8")))


def _norm(value: str) -> str:
    return " ".join(value.lower().replace("ё", "е").replace("-", " ").split())


CITY_NORM_MAP = {_norm(city): city for city in ALL_CITIES}

CITY_ALIASES = {
    "мск": "Москва",
    "спб": "Санкт-Петербург",
    "питер": "Санкт-Петербург",
    "збк": "Забайкальск",
    "забойкальск": "Забайкальск",
    "высокую гору": "Высокая Гора",
    "нск": "Новосибирск",
    "новосиб": "Новосибирск",
    "екб": "Екатеринбург",
    "кзн": "Казань",
    "крд": "Краснодар",
    "рнд": "Ростов-на-Дону",
    "нн": "Нижний Новгород",
    "члб": "Челябинск",
    "челяба": "Челябинск",
    "челяюинск": "Челябинск",
    "крск": "Красноярск",
    "тмн": "Тюмень",
    "прм": "Пермь",
    "перьмь": "Пермь",
    "брн": "Барнаул",
    "кем": "Кемерово",
    "нвкз": "Новокузнецк",
    "ирк": "Иркутск",
    "уу": "Улан-Удэ",
    "улан уде": "Улан-Удэ",
    "срг": "Сургут",
    "нврт": "Нижневартовск",
    "мгн": "Магнитогорск",
    "орб": "Оренбург",
    "смр": "Самара",
    "тлт": "Тольятти",
    "влг": "Волгоград",
    "врн": "Воронеж",
    "срт": "Саратов",
    "пнз": "Пенза",
    "улн": "Ульяновск",
    "иж": "Ижевск",
    "крв": "Киров",
    "твр": "Тверь",
    "клг": "Калуга",
    "рзн": "Рязань",
    "блг": "Белгород",
    "лпц": "Липецк",
    "чбкс": "Чебоксары",
    "ств": "Ставрополь",
    "нврс": "Новороссийск",
    "астр": "Астрахань",
    "мхч": "Махачкала",
    "клнг": "Калининград",
    "мурм": "Мурманск",
    "арх": "Архангельск",
    "птз": "Петрозаводск",
    "влдв": "Владивосток",
    "влад": "Владивосток",
    "владивасток": "Владивосток",
    "хбр": "Хабаровск",
    "блгв": "Благовещенск",
    "якт": "Якутск",
    "нхд": "Находка",
    "н.бестях": "Нижний Бестях",
    "н. бестях": "Нижний Бестях",
    "н бестях": "Нижний Бестях",
    "бестях": "Нижний Бестях",
    "усс": "Уссурийск",
    "ярик": "Ярославль",
    "ярсл": "Ярославль",
    "чебы": "Чебоксары",
    "влгд": "Волгодонск",
    "алмата": "Алматы",
}

_CITY_CANONICAL = {**CITY_NORM_MAP, **CITY_ALIASES}
_CITY_KEYS = sorted(_CITY_CANONICAL, key=len, reverse=True)


def _city_pattern(key: str) -> str:
    return re.escape(key).replace(r"\ ", r"[\s-]+")


_CITY_RE = re.compile(
    rf"(?<![а-яё])(?:{'|'.join(_city_pattern(key) for key in _CITY_KEYS)})(?![а-яё])",
    re.IGNORECASE,
)


_REGION_RE = re.compile(r"\(([^)]*(?:область|край|республика|автономн\w*)[^)]*)\)", re.I)


def _region_route(text: str) -> tuple[str, str] | None:
    cities: list[str] = []
    for match in _REGION_RE.finditer(text):
        words = re.findall(r"[А-ЯЁа-яё-]+", text[: match.start()])[-4:]
        for size in range(len(words), 0, -1):
            candidate = " ".join(words[-size:])
            city = _CITY_CANONICAL.get(_norm(candidate))
            if city:
                cities.append(city)
                break
    return (cities[0], cities[1]) if len(cities) == 2 else None


def extract_explicit_route(text: str) -> tuple[str, str] | None:
    value = text.lower().replace("ё", "е")
    matches = list(_CITY_RE.finditer(value))
    if len(matches) == 2:
        first, second = matches
        separator = value[first.end() : second.start()]
        if re.fullmatch(r"\s*(?:-|—|–|→)\s*", separator):
            return (
                _CITY_CANONICAL[_norm(first.group(0))],
                _CITY_CANONICAL[_norm(second.group(0))],
            )
    return _region_route(text)


def extract_route_regions(text: str) -> tuple[str | None, str | None]:
    regions = [" ".join(match.group(1).split()).strip(" ,.;:") for match in _REGION_RE.finditer(text)]
    if len(regions) == 2:
        return regions[0], regions[1]
    return None, None


def extract_region_for_city(text: str, city: str | None) -> str | None:
    if not city:
        return None
    names = [city] + [alias for alias, canonical in CITY_ALIASES.items() if canonical == city]
    for name in names:
        match = re.search(rf"{re.escape(name)}\s*\(\s*([^)]+?)\s*\)", text, re.I)
        if match:
            region = " ".join(match.group(1).split()).strip(" ,.;:")
            if region and len(region) <= 120 and re.search(
                r"область|край|республика|автономн\w*", region, re.I
            ):
                return region
    return None


def normalize_city_name(raw: str | None) -> str:
    value = " ".join((raw or "").strip().split()).strip(" ,.;:")
    key = _norm(value)
    if key in CITY_ALIASES:
        return CITY_ALIASES[key]
    if key in CITY_NORM_MAP:
        return CITY_NORM_MAP[key]
    return re.sub(r"^(?:г(?:ород)?|с(?:ело)?|пос(?:ёлок)?)[. ]+", "", value, flags=re.I)
