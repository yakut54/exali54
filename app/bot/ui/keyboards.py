def main_menu_keyboard(is_bot_admin: bool = False, can_admin: bool = False) -> list[list[dict]]:
    rows: list[list[dict]] = []
    if is_bot_admin:
        rows.append(
            [
                {
                    "type": "callback",
                    "text": "📝 Опубликовать заявку",
                    "payload": "screen:channel_request",
                    "intent": "default",
                }
            ]
        )
    if can_admin:
        rows.append(
            [
                {
                    "type": "callback",
                    "text": "🛠 Админка",
                    "payload": "screen:admin",
                    "intent": "default",
                }
            ]
        )
    return rows


def back_to_home_keyboard() -> list[list[dict]]:
    return [[{"type": "callback", "text": "← В меню", "payload": "screen:home", "intent": "default"}]]


def keep_result_menu_keyboard() -> list[list[dict]]:
    return [[{"type": "callback", "text": "← В меню", "payload": "screen:home_new", "intent": "default"}]]


def publication_result_keyboard(is_bot_admin: bool = False, can_admin: bool = False) -> list[list[dict]]:
    rows = [
        [
            {
                "type": "callback",
                "text": "📝 Опубликовать ещё",
                "payload": "screen:channel_request",
                "intent": "positive",
            }
        ]
    ]
    if can_admin:
        rows.append(
            [
                {
                    "type": "callback",
                    "text": "🛠 Админка",
                    "payload": "screen:admin",
                    "intent": "default",
                }
            ]
        )
    rows.append([{"type": "callback", "text": "← В меню", "payload": "screen:home_new", "intent": "default"}])
    return rows


def admin_keyboard() -> list[list[dict]]:
    return channel_admin_keyboard()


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
