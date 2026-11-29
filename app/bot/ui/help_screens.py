HELP_INTRO = (
    "**❓ Как пользоваться ботом**\n"
    "Выбери раздел или просто пришли заявку текстом.\n\n"
    "Я считаю маржу и расстояние, проверяю ИНН и собираю ТТН в PDF."
)

HELP_SECTIONS: dict[str, str] = {
    "calc": (
        "**🧮 Калькулятор рейса**\n"
        "Пришли маршрут и две ставки:\n"
        "`нск омск 20т 140 с ндс / 100 ип`\n\n"
        "Если известна только ставка клиента, я спрошу ставку перевозчика.\n"
        "Можно указать желаемую прибыль:\n`мск тлт 140 с ндс хочу 20к`\n\n"
        "Расстояние и ₽/км:\n`Уссурийск Москва 750 тыс нал` или `спб мск`\n\n"
        "Можно просто переслать пост из чата — посчитаю и соберу объявление для поиска машины."
    ),
    "inn": (
        "**🛡 Проверка ИНН**\n"
        "Пришли 10 или 12 цифр ИНН:\n`7707083893`\n\n"
        "Покажу статус, дату регистрации, руководителя, ОКВЭД и адрес.\n"
        "Проверю профиль ОКВЭД и дам ссылку на реестр ГосЛог."
    ),
    "ttn": (
        "**📄 Сбор ТТН**\n"
        "Нажми «📄 ТТН» и отправь водителю ссылку.\n"
        "Водитель пришлёт фото страниц ТТН.\n\n"
        "Я отсею размытые и тёмные фото, соберу остальные страницы в PDF "
        "и отправлю документ логисту."
    ),
    "tax": (
        "**⚙️ Налоговый режим**\n"
        "Выбери режим в разделе «⚙️ Налоговый режим».\n\n"
        "Он влияет на НДС, налог, прибыль и минимальную ставку."
    ),
}


def help_text(section: str | None = None) -> str:
    return HELP_SECTIONS.get(section, HELP_INTRO)


def help_menu_keyboard() -> list[list[dict]]:
    return [
        [
            {"type": "callback", "text": "🧮 Калькулятор рейса", "payload": "help:calc", "intent": "default"},
            {"type": "callback", "text": "🛡 ИНН", "payload": "help:inn", "intent": "default"},
        ],
        [
            {"type": "callback", "text": "📄 ТТН", "payload": "help:ttn", "intent": "default"},
            {"type": "callback", "text": "⚙️ Налоговый режим", "payload": "help:tax", "intent": "default"},
        ],
        [{"type": "callback", "text": "← В меню", "payload": "screen:home", "intent": "default"}],
    ]


def help_section_keyboard() -> list[list[dict]]:
    return [
        [
            {"type": "callback", "text": "← Все разделы", "payload": "screen:help", "intent": "default"},
            {"type": "callback", "text": "🏠 В меню", "payload": "screen:home", "intent": "default"},
        ]
    ]
