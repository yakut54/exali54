def main_menu_keyboard(is_bot_admin: bool = False, can_admin: bool = False) -> list[list[dict]]:
    rows: list[list[dict]] = [
        [
            {
                "type": "callback",
                "text": "📋 Мои заявки",
                "payload": "screen:my_requests",
                "intent": "default",
            }
        ]
    ]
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


def publication_result_keyboard(
    is_bot_admin: bool = False,
    can_admin: bool = False,
    request_id: int | None = None,
    can_edit: bool = True,
    can_delete: bool = True,
) -> list[list[dict]]:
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
    if request_id is not None:
        actions = []
        if can_edit:
            actions.append(
                {
                    "type": "callback",
                    "text": "✏️ Редактировать",
                    "payload": f"channel:edit:{request_id}",
                    "intent": "default",
                }
            )
        if can_delete:
            actions.append(
                {
                    "type": "callback",
                    "text": "🗑 Удалить",
                    "payload": f"channel:delete:{request_id}",
                    "intent": "default",
                }
            )
        if actions:
            rows.append(actions)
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
                "text": "✏️ Редактировать",
                "payload": f"channel:edit:{request_id}",
                "intent": "default",
            },
            {
                "type": "callback",
                "text": "🗑 Удалить",
                "payload": f"channel:delete:{request_id}",
                "intent": "default",
            },
        ],
    ]


def channel_request_incomplete_keyboard(request_id: int) -> list[list[dict]]:
    return [
        [
            {
                "type": "callback",
                "text": "✏️ Продолжить редактирование",
                "payload": f"channel:edit:{request_id}",
                "intent": "default",
            }
        ],
        [
            {
                "type": "callback",
                "text": "🗑 Удалить",
                "payload": f"channel:delete:{request_id}",
                "intent": "default",
            }
        ],
        [{"type": "callback", "text": "← В меню", "payload": "screen:home_new", "intent": "default"}],
    ]


def my_requests_keyboard(requests: list[dict]) -> list[list[dict]]:
    labels = {"draft": "черновик", "ready": "готово", "publishing": "публикуется", "published": "опубликовано", "failed": "ошибка", "deleted": "удалено"}
    rows = []
    for request in requests:
        kind = "Груз" if request.get("type") == "cargo" else "Транспорт" if request.get("type") == "transport" else "Заявка"
        rows.append(
            [
                {
                    "type": "callback",
                    "text": f"{kind} · {labels.get(request['status'], request['status'])}",
                    "payload": f"requests:view:{request['id']}",
                    "intent": "default",
                }
            ]
        )
    rows.append([{"type": "callback", "text": "← В меню", "payload": "screen:home_new", "intent": "default"}])
    return rows


def channel_request_edit_keyboard(request_id: int, revision: int) -> list[list[dict]]:
    return [
        [
            {
                "type": "callback",
                "text": "💾 Сохранить изменения в канале",
                "payload": f"channel:edit_save:{request_id}:{revision}",
                "intent": "positive",
            }
        ],
        [
            {
                "type": "callback",
                "text": "Отмена",
                "payload": f"channel:edit_cancel:{request_id}:{revision}",
                "intent": "default",
            }
        ],
    ]


def channel_request_delete_keyboard(request_id: int) -> list[list[dict]]:
    return [
        [
            {
                "type": "callback",
                "text": "🗑 Да, удалить",
                "payload": f"channel:delete_confirm:{request_id}",
                "intent": "negative",
            }
        ],
        [
            {
                "type": "callback",
                "text": "Отмена",
                "payload": f"channel:delete_cancel:{request_id}",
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
