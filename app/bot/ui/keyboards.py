TAX_SHORT_NAMES: dict[str, str] = {
    "osno_22": "ОСНО 22%",
    "usn_22_nds": "УСН + НДС 22%",
    "usn_5_nds": "УСН + НДС 5%",
    "usn_7_nds": "УСН + НДС 7%",
    "usn_6": "УСН 6% • Рейс",
    "usn_6_agent": "УСН 6% • Агент",
    "usn_15": "УСН 15%",
}


def main_menu_keyboard(is_bot_admin: bool = False, can_admin: bool = False) -> list[list[dict]]:
    rows = [
        [{"type": "callback", "text": "🧮 Калькулятор рейса", "payload": "screen:calc", "intent": "default"}],
        [
            {"type": "callback", "text": "🛡 ИНН", "payload": "screen:inn", "intent": "default"},
            {"type": "callback", "text": "📄 ТТН", "payload": "screen:ttn", "intent": "default"},
        ],
        [{"type": "callback", "text": "⚙️ Налоговый режим", "payload": "screen:tax", "intent": "default"}],
        [{"type": "callback", "text": "❓ Как пользоваться", "payload": "screen:help", "intent": "default"}],
    ]
    if is_bot_admin:
        rows.insert(
            1,
            [
                {
                    "type": "callback",
                    "text": "📝 Опубликовать заявку",
                    "payload": "screen:channel_request",
                    "intent": "default",
                }
            ],
        )
    if can_admin:
        rows.insert(
            1,
            [
                {
                    "type": "callback",
                    "text": "🛠 Админка",
                    "payload": "screen:admin",
                    "intent": "default",
                }
            ],
        )
    return rows


def tax_modes_keyboard(current_mode: str) -> list[list[dict]]:
    def btn(code: str) -> dict:
        is_active = code == current_mode
        mark = "✅ " if is_active else ""
        return {
            "type": "callback",
            "text": f"{mark}{TAX_SHORT_NAMES[code]}",
            "payload": f"tax:{code}",
            "intent": "positive" if is_active else "default",
        }

    return [
        [btn("osno_22"), btn("usn_22_nds")],
        [btn("usn_5_nds"), btn("usn_7_nds")],
        [btn("usn_6"), btn("usn_6_agent")],
        [btn("usn_15"), {"type": "callback", "text": "← Назад", "payload": "screen:home", "intent": "default"}],
    ]


def back_to_home_keyboard() -> list[list[dict]]:
    return [[{"type": "callback", "text": "← В меню", "payload": "screen:home", "intent": "default"}]]


def keep_result_menu_keyboard() -> list[list[dict]]:
    return [[{"type": "callback", "text": "← В меню", "payload": "screen:home_new", "intent": "default"}]]


def calc_result_keyboard(order_id: int) -> list[list[dict]]:
    return [
        [
            {
                "type": "callback",
                "text": "✏️ Другая ставка перевозчика",
                "payload": f"calc:recalc:{order_id}",
                "intent": "default",
            }
        ],
        [
            {
                "type": "callback",
                "text": "📋 Пост для поиска машины",
                "payload": f"calc:post:{order_id}",
                "intent": "default",
            }
        ],
        [{"type": "callback", "text": "← В меню", "payload": "screen:home_new", "intent": "default"}],
    ]


def ttn_driver_keyboard() -> list[list[dict]]:
    return [
        [{"type": "callback", "text": "✅ Готово (отправить PDF логисту)", "payload": "ttn:done", "intent": "positive"}]
    ]


def ttn_bad_photo_keyboard(has_pages: bool = False) -> list[list[dict]]:
    rows = [[{"type": "callback", "text": "⚠️ Всё равно приложить", "payload": "ttn:force_last", "intent": "default"}]]
    if has_pages:
        rows.append(
            [
                {
                    "type": "callback",
                    "text": "✅ Готово (отправить PDF логисту)",
                    "payload": "ttn:done",
                    "intent": "positive",
                }
            ]
        )
    return rows


def admin_keyboard(free_beta: bool = True) -> list[list[dict]]:
    action_label = "💳 Включить платный режим" if free_beta else "🟢 Включить бесплатную бету"
    return [
        [
            {"type": "callback", "text": "📊 Сводка", "payload": "admin:stats", "intent": "default"},
            {"type": "callback", "text": "⚠️ Нераспознанные заявки", "payload": "admin:fails", "intent": "default"},
        ],
        [{"type": "callback", "text": action_label, "payload": "admin:toggle_beta", "intent": "default"}],
        [
            {
                "type": "callback",
                "text": "📢 Опубликовать пост в канал",
                "payload": "admin:channel_post",
                "intent": "default",
            }
        ],
        [
            {"type": "callback", "text": "📢 Рассылка", "payload": "admin:broadcast", "intent": "default"},
            {"type": "callback", "text": "← В меню", "payload": "screen:home_new", "intent": "default"},
        ],
    ]


def channel_request_preview_keyboard(request_id: int) -> list[list[dict]]:
    return [
        [
            {
                "type": "callback",
                "text": "✅ Опубликовать в канал",
                "payload": f"channel:publish:{request_id}",
                "intent": "positive",
            }
        ],
        [
            {
                "type": "callback",
                "text": "✏️ Написать заново",
                "payload": f"channel:rewrite:{request_id}",
                "intent": "default",
            }
        ],
    ]


def channel_admin_keyboard() -> list[list[dict]]:
    return [
        [
            {
                "type": "callback",
                "text": "📢 Опубликовать пост в канал",
                "payload": "admin:channel_post",
                "intent": "default",
            }
        ],
        [{"type": "callback", "text": "← В меню", "payload": "screen:home_new", "intent": "default"}],
    ]


def channel_request_keyboard(bot_username: str) -> list[list[dict]]:
    if not bot_username:
        raise ValueError("Bot username is required")
    return [
        [
            {
                "type": "link",
                "text": "Опубликовать заявку",
                "url": f"https://max.ru/{bot_username}?start=new_request",
            }
        ]
    ]
