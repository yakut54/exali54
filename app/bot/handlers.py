"""Маршрутизация апдейтов MAX: callback-кнопки, команды и свободный текст."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace

from config import settings
from services.admin import (
    admin_callback,
    admin_panel_text,
    channel_admin_panel_text,
    publish_admin_channel_post,
    run_broadcast,
)
from services.channel.admins import can_publish_channel_posts, is_bot_admin, is_channel_admin
from services.channel.publisher import ChannelConfigurationError, publish_channel_request
from services.channel.request_flow import (
    PreparedChannelRequest,
    is_full_request_text,
    parsed_from_context,
    prepare_channel_request,
    prepare_from_parsed,
    request_context,
    request_type_from_text,
)
from services.channel.store import (
    claim_channel_request_for_publish,
    complete_channel_publication,
    create_channel_request,
    delete_ready_channel_request,
    fail_channel_publication,
    get_channel_request,
    record_channel_post,
)
from services.channel.validation import normalize_phone
from services.calculations.calc_flow import build_calc_reply, start_recalc_carrier
from services.calculations.calc_parse import format_cargo_post
from services.distance import get_road_distance_km
from services.inn.inn_flow import build_inn_reply, is_inn_text, is_order_text
from services.orders import clear_user_state, get_order, get_user_state, set_user_state
from services.ttn.ttn_flow import (
    finish_driver_ttn,
    handle_driver_photos,
    handle_driver_start,
    start_ttn_for_logist,
)
from services.ttn.ttn_pending import accept_pending as accept_pending_ttn_photo
from services.users import TAX_LABELS, get_or_create_user, is_free_beta_mode, set_user_tax_mode

from bot.parsing.updates import (
    edit_or_send,
    extract_chat_id,
    extract_chat_type,
    extract_attachment_types,
    extract_image_urls,
    extract_msg_body,
    extract_start_payload,
    extract_user_id,
    send_fresh_menu,
    send_home_screen,
)
from bot.transport.client import MaxClient
from bot.ui.help_screens import help_menu_keyboard, help_section_keyboard, help_text
from bot.ui.keyboards import (
    admin_keyboard,
    back_to_home_keyboard,
    channel_admin_keyboard,
    channel_request_preview_keyboard,
    keep_result_menu_keyboard,
    main_menu_keyboard,
    tax_modes_keyboard,
    ttn_driver_keyboard,
)
from bot.ui.screens import screen_text

Keyboard = list[list[dict]]
logger = logging.getLogger("max-bot.handlers")

# Ссылки на фоновые задачи: без них event loop держит лишь слабую ссылку,
# и задача может быть собрана GC до завершения.
_background: set[asyncio.Task] = set()


def _spawn(coro: Awaitable) -> None:
    task = asyncio.create_task(coro)
    _background.add(task)
    task.add_done_callback(_background.discard)


def _is_channel_update(payload: dict) -> bool:
    if extract_chat_type(payload) == "channel":
        return True
    chat_id = extract_chat_id(payload)
    return chat_id is not None and chat_id < 0


async def _main_menu_keyboard(user_id: int, max_client: MaxClient) -> Keyboard:
    bot_admin = is_bot_admin(user_id)
    can_admin = bot_admin or await is_channel_admin(user_id, max_client)
    return main_menu_keyboard(is_bot_admin=bot_admin, can_admin=can_admin)


# --------------------------------------------------------------------------- #
# Callback-кнопки
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class CallbackCtx:
    chat_id: int
    user_id: int
    mid: str | None
    old_text: str
    tax: str
    data: str
    client: MaxClient

    async def edit(self, text: str, kb: Keyboard) -> None:
        await edit_or_send(self.chat_id, self.user_id, self.mid, text, kb, self.client)

    async def fresh(self, text: str, kb: Keyboard) -> None:
        await send_fresh_menu(self.chat_id, self.user_id, text, kb, self.client)


async def _cb_home_new(ctx: CallbackCtx) -> None:
    bot_admin = is_bot_admin(ctx.user_id)
    can_admin = bot_admin or await is_channel_admin(ctx.user_id, ctx.client)
    await send_home_screen(
        ctx.chat_id,
        ctx.user_id,
        ctx.mid,
        ctx.old_text,
        ctx.tax,
        ctx.client,
        is_bot_admin=bot_admin,
        can_admin=can_admin,
    )


_CHANNEL_REQUEST_INTRO = (
    "Опиши заявку одним сообщением.\n\n"
    "Пример груза:\n"
    "«Апельсины 20 тонн, Новосибирск — Якутск на завтра, "
    "ставка 200 тыс, тел. 8-999-123-45-67»\n\n"
    "Пример транспорта:\n"
    "«Свободная фура 20т в Новосибирске, "
    "готов ехать на Москву, 8-999-123-45-67»\n\n"
    "Укажи телефон — он будет виден в посте.\n"
    "Необязательные детали можно не указывать."
)


async def _cb_channel_request(ctx: CallbackCtx) -> None:
    if ctx.user_id != settings.ADMIN_USER_ID:
        return
    await set_user_state(ctx.user_id, "wait_channel_request", context={"source": "admin_menu"})
    await ctx.fresh(_CHANNEL_REQUEST_INTRO, back_to_home_keyboard())


async def _cb_admin_panel(ctx: CallbackCtx) -> None:
    bot_admin = is_bot_admin(ctx.user_id)
    if not bot_admin and not await is_channel_admin(ctx.user_id, ctx.client):
        return
    await clear_user_state(ctx.user_id)
    if bot_admin:
        free_beta = await is_free_beta_mode()
        await ctx.edit(admin_panel_text(free_beta), admin_keyboard(free_beta))
    else:
        await ctx.edit(channel_admin_panel_text(), channel_admin_keyboard())


async def _cb_help(ctx: CallbackCtx) -> None:
    await clear_user_state(ctx.user_id)
    await ctx.edit(help_text(), help_menu_keyboard())


async def _cb_help_section(ctx: CallbackCtx) -> None:
    await ctx.edit(help_text(ctx.data.removeprefix("help:")), help_section_keyboard())


async def _cb_home_or_calc(ctx: CallbackCtx) -> None:
    await clear_user_state(ctx.user_id)
    screen = ctx.data.removeprefix("screen:")
    kb = await _main_menu_keyboard(ctx.user_id, ctx.client) if screen == "home" else back_to_home_keyboard()
    await ctx.edit(screen_text(screen, ctx.tax), kb)


async def _cb_tax_screen(ctx: CallbackCtx) -> None:
    await ctx.edit(screen_text("tax", ctx.tax), tax_modes_keyboard(ctx.tax))


async def _cb_tax_set(ctx: CallbackCtx) -> None:
    new_tax = ctx.data.removeprefix("tax:")
    if new_tax not in TAX_LABELS:
        return
    await set_user_tax_mode(ctx.user_id, new_tax)
    await ctx.edit(screen_text("tax", new_tax), tax_modes_keyboard(new_tax))


async def _cb_inn_screen(ctx: CallbackCtx) -> None:
    await set_user_state(ctx.user_id, "wait_inn")
    await ctx.edit(screen_text("inn", ctx.tax), back_to_home_keyboard())


async def _cb_ttn_screen(ctx: CallbackCtx) -> None:
    reply, kb = await start_ttn_for_logist(ctx.user_id, ctx.chat_id, ctx.client.bot_username)
    await ctx.fresh(reply, kb)


async def _cb_ttn_finish(ctx: CallbackCtx) -> None:
    """«✅ Готово» и «Всё равно приложить» у водителя."""
    if ctx.mid and ctx.old_text:
        with contextlib.suppress(Exception):
            await ctx.client.edit_message(ctx.mid, ctx.old_text, [])
    state = await get_user_state(ctx.user_id) or {}
    shipment_id = state.get("order_id")
    if state.get("state") != "wait_ttn_photo" or not shipment_id:
        await ctx.fresh("ℹ️ Этот рейс уже закрыт. PDF уже отправлен логисту.", keep_result_menu_keyboard())
    elif ctx.data == "ttn:done":
        await ctx.fresh(await finish_driver_ttn(ctx.user_id, shipment_id, ctx.client), keep_result_menu_keyboard())
    else:
        reply, kb = await accept_pending_ttn_photo(ctx.user_id, shipment_id)
        await ctx.fresh(reply, kb or ttn_driver_keyboard())


async def _cb_recalc(ctx: CallbackCtx) -> None:
    order_id = ctx.data.removeprefix("calc:recalc:")
    if not order_id.isdigit():
        return
    if reply := await start_recalc_carrier(ctx.user_id, int(order_id), ctx.tax):
        await ctx.fresh(reply, back_to_home_keyboard())


async def _cb_cargo_post(ctx: CallbackCtx) -> None:
    order_id = ctx.data.removeprefix("calc:post:")
    if not order_id.isdigit():
        return
    order = await get_order(int(order_id), ctx.user_id)
    if not order:
        return
    distance = await get_road_distance_km(order["route_from"], order["route_to"])
    await ctx.fresh(format_cargo_post(order, distance[0] if distance else None), keep_result_menu_keyboard())


async def _finish_channel_request_preview(
    ctx: MessageCtx,
    prepared: PreparedChannelRequest,
    raw_text: str,
) -> None:
    request_id = await create_channel_request(
        ctx.user_id,
        raw_text,
        prepared.parsed,
        prepared.formatted_text,
        prepared.metrics,
    )
    await set_user_state(ctx.user_id, "wait_channel_request_preview", channel_request_id=request_id)
    await ctx.fresh(prepared.formatted_text, channel_request_preview_keyboard(request_id))


async def _publish_channel_request_callback(ctx: CallbackCtx, request_id: int) -> None:
    request = await get_channel_request(request_id, ctx.user_id)
    if not request:
        await ctx.fresh("⚠️ Черновик заявки не найден.", back_to_home_keyboard())
        return
    if request["status"] == "published":
        reply = "✅ Эта заявка уже опубликована."
        if request.get("url"):
            reply += f"\n{request['url']}"
        await ctx.fresh(reply, keep_result_menu_keyboard())
        return
    if request["status"] == "publishing":
        await ctx.fresh("⏳ Заявка уже публикуется.", keep_result_menu_keyboard())
        return

    claimed = await claim_channel_request_for_publish(request_id, ctx.user_id)
    if not claimed:
        await ctx.fresh("⚠️ Не удалось начать публикацию. Обновите превью и попробуйте снова.", back_to_home_keyboard())
        return

    try:
        published = await publish_channel_request(ctx.client, request["formatted_text"])
    except Exception:
        await fail_channel_publication(request_id)
        logger.exception("Failed to publish channel request %s", request_id)
        await ctx.fresh(
            "⚠️ Не удалось опубликовать заявку. Проверь логи сервера и попробуй позже.",
            back_to_home_keyboard(),
        )
        return

    try:
        await complete_channel_publication(request_id, published.mid, published.url)
        await record_channel_post(
            kind=request["type"],
            request_id=request_id,
            admin_user_id=None,
            mid=published.mid,
            url=published.url,
            text=request["formatted_text"],
        )
    except Exception:
        logger.exception("Channel request %s was published but not saved", request_id)

    await clear_user_state(ctx.user_id)
    reply = "✅ Заявка опубликована в канале."
    if published.url:
        reply += f"\n{published.url}"
    await ctx.fresh(reply, keep_result_menu_keyboard())


async def _rewrite_channel_request_callback(ctx: CallbackCtx, request_id: int) -> None:
    deleted = await delete_ready_channel_request(request_id, ctx.user_id)
    if not deleted:
        await ctx.fresh("⚠️ Эту заявку уже нельзя переписать.", keep_result_menu_keyboard())
        return
    await set_user_state(ctx.user_id, "wait_channel_request")
    await ctx.fresh("Пришли заявку заново одним сообщением.", back_to_home_keyboard())


async def _cb_channel_action(ctx: CallbackCtx) -> None:
    parts = ctx.data.split(":")
    if len(parts) != 3 or parts[0] != "channel" or not parts[2].isdigit():
        return
    request_id = int(parts[2])
    if parts[1] == "publish":
        await _publish_channel_request_callback(ctx, request_id)
    elif parts[1] == "rewrite":
        await _rewrite_channel_request_callback(ctx, request_id)


async def _cb_admin(ctx: CallbackCtx) -> None:
    if ctx.data == "admin:channel_post":
        if not await can_publish_channel_posts(ctx.user_id, ctx.client):
            return
    elif not is_bot_admin(ctx.user_id):
        return
    reply, kb = await admin_callback(ctx.user_id, ctx.data)
    await ctx.edit(reply, kb)


CallbackHandler = Callable[[CallbackCtx], Awaitable[None]]

# Точное совпадение payload -> обработчик.
_CALLBACK_EXACT: dict[str, CallbackHandler] = {
    "screen:home_new": _cb_home_new,
    "screen:admin": _cb_admin_panel,
    "screen:channel_request": _cb_channel_request,
    "screen:help": _cb_help,
    "screen:home": _cb_home_or_calc,
    "screen:calc": _cb_home_or_calc,
    "screen:tax": _cb_tax_screen,
    "screen:inn": _cb_inn_screen,
    "screen:ttn": _cb_ttn_screen,
    "ttn:done": _cb_ttn_finish,
    "ttn:force_last": _cb_ttn_finish,
}

# Префикс payload -> обработчик (проверяются по порядку).
_CALLBACK_PREFIX: tuple[tuple[str, CallbackHandler], ...] = (
    ("help:", _cb_help_section),
    ("tax:", _cb_tax_set),
    ("calc:recalc:", _cb_recalc),
    ("calc:post:", _cb_cargo_post),
    ("channel:", _cb_channel_action),
    ("admin:", _cb_admin),
)


def _resolve_callback(data: str) -> CallbackHandler | None:
    if handler := _CALLBACK_EXACT.get(data):
        return handler
    for prefix, handler in _CALLBACK_PREFIX:
        if data.startswith(prefix):
            return handler
    return None


async def _handle_callback(payload: dict, max_client: MaxClient) -> None:
    if _is_channel_update(payload):
        return
    cb = payload.get("callback")
    chat_id, user_id = extract_chat_id(payload), extract_user_id(payload)
    if not isinstance(cb, dict) or chat_id is None or user_id is None:
        return
    cb_id = cb.get("callback_id") if isinstance(cb.get("callback_id"), str) else None
    data = cb.get("payload", "")
    if not isinstance(data, str):
        return
    mid, old_text = extract_msg_body(payload)
    if data == "screen:dist":  # старая кнопка «Расстояние» теперь живёт внутри калькулятора
        data = "screen:calc"
    if cb_id:
        toast = f"✅ {TAX_LABELS.get(data.removeprefix('tax:'), '')}" if data.startswith("tax:") else "⏳"
        _spawn(max_client.answer_callback(cb_id, notification=toast))
    handler = _resolve_callback(data)
    if handler is None:
        return
    tax = (await get_or_create_user(user_id))["tax_mode"]
    await handler(CallbackCtx(chat_id, user_id, mid, old_text, tax, data, max_client))


# --------------------------------------------------------------------------- #
# Сообщения и команды
# --------------------------------------------------------------------------- #


async def _on_bot_started(payload: dict, max_client: MaxClient) -> None:
    if _is_channel_update(payload):
        return
    chat_id, user_id = extract_chat_id(payload), extract_user_id(payload)
    if user_id is None:
        return
    user = await get_or_create_user(user_id)
    start_payload = extract_start_payload(payload)
    if start_payload == "new_request":
        await set_user_state(user_id, "wait_channel_request", context={"source": "channel"})
        await send_fresh_menu(
            chat_id,
            user_id,
            _CHANNEL_REQUEST_INTRO,
            back_to_home_keyboard(),
            max_client,
            direct_uid=user_id,
        )
        return
    await clear_user_state(user_id)
    reply = await handle_driver_start(user_id, start_payload)
    tax = user["tax_mode"]
    menu = [] if reply else await _main_menu_keyboard(user_id, max_client)
    await send_fresh_menu(
        chat_id,
        user_id,
        reply or screen_text("home", tax),
        menu,
        max_client,
        direct_uid=user_id,
    )


@dataclass(frozen=True)
class MessageCtx:
    chat_id: int
    user_id: int
    tax: str
    text: str
    payload: dict
    client: MaxClient

    async def fresh(self, text: str, kb: Keyboard) -> None:
        await send_fresh_menu(self.chat_id, self.user_id, text, kb, self.client)


async def _cmd_start(ctx: MessageCtx) -> None:
    await clear_user_state(ctx.user_id)
    reply = await handle_driver_start(ctx.user_id, extract_start_payload(ctx.payload))
    menu = [] if reply else await _main_menu_keyboard(ctx.user_id, ctx.client)
    await ctx.fresh(reply or screen_text("home", ctx.tax), menu)


async def _cmd_tax(ctx: MessageCtx) -> None:
    await clear_user_state(ctx.user_id)
    await ctx.fresh(screen_text("tax", ctx.tax), tax_modes_keyboard(ctx.tax))


async def _cmd_inn(ctx: MessageCtx) -> None:
    await set_user_state(ctx.user_id, "wait_inn")
    await ctx.fresh(screen_text("inn", ctx.tax), back_to_home_keyboard())


async def _cmd_calc(ctx: MessageCtx) -> None:
    await clear_user_state(ctx.user_id)
    await ctx.fresh(screen_text("calc", ctx.tax), back_to_home_keyboard())


async def _cmd_help(ctx: MessageCtx) -> None:
    await clear_user_state(ctx.user_id)
    await ctx.fresh(help_text(), help_menu_keyboard())


async def _cmd_admin(ctx: MessageCtx) -> None:
    bot_admin = is_bot_admin(ctx.user_id)
    if not bot_admin and not await is_channel_admin(ctx.user_id, ctx.client):
        return
    await clear_user_state(ctx.user_id)
    if bot_admin:
        free_beta = await is_free_beta_mode()
        await ctx.fresh(admin_panel_text(free_beta), admin_keyboard(free_beta))
    else:
        await ctx.fresh(channel_admin_panel_text(), channel_admin_keyboard())


# Порядок важен: сопоставление идёт по startswith.
_COMMANDS: tuple[tuple[str, Callable[[MessageCtx], Awaitable[None]]], ...] = (
    ("/start", _cmd_start),
    ("/tax", _cmd_tax),
    ("/inn", _cmd_inn),
    ("/calc", _cmd_calc),
    ("/help", _cmd_help),
    ("/admin", _cmd_admin),
)

_UNSUPPORTED_PHOTO = (
    "📷 Фото принимаю только в разделе **«📄 ТТН»** — по ссылке для водителя.\n\n"
    "Если это скриншот заявки или ИНН, пришли текст — я сразу помогу."
)
_UNSUPPORTED_ATTACHMENT = (
    "🎙 Голосовые, файлы и стикеры пока не читаю.\n"
    "Пришли маршрут, ставку или ИНН текстом — я помогу."
)


async def _handle_admin_channel_post(ctx: MessageCtx) -> None:
    image_urls = extract_image_urls(ctx.payload)
    attachment_types = extract_attachment_types(ctx.payload)
    if not ctx.text.strip() and not image_urls and not attachment_types:
        return
    unsupported = [kind for kind in attachment_types if kind != "image"]
    if not ctx.text.strip() and not image_urls:
        await ctx.fresh("⚠️ Не удалось прочитать изображение. Пришли фото ещё раз.", back_to_home_keyboard())
        return
    if unsupported:
        await ctx.fresh(
            "⚠️ Можно публиковать только текст и изображения.\n"
            "Убери файлы, голосовые, стикеры и другие вложения.",
            back_to_home_keyboard(),
        )
        return

    try:
        _, url = await publish_admin_channel_post(ctx.user_id, ctx.text, image_urls, ctx.client)
    except ChannelConfigurationError:
        logger.exception("Channel publication is not configured")
        await ctx.fresh(
            "⚠️ Публикация недоступна: проверь MAX_CHANNEL_ID и MAX_BOT_USERNAME.",
            back_to_home_keyboard(),
        )
        return
    except Exception:
        logger.exception("Failed to publish admin channel post")
        await ctx.fresh(
            "⚠️ Не удалось опубликовать пост. Проверь права бота в канале и логи сервера.",
            back_to_home_keyboard(),
        )
        return

    reply = "✅ Пост опубликован в канале."
    if url:
        reply += f"\n{url}"
    await ctx.fresh(reply, keep_result_menu_keyboard())


async def _route_prepared_channel_request(
    ctx: MessageCtx,
    prepared: PreparedChannelRequest,
    raw_text: str,
) -> None:
    validation = prepared.validation
    if validation.parse_failed or validation.missing_content:
        await set_user_state(ctx.user_id, "wait_channel_request")
        await ctx.fresh(validation.message, back_to_home_keyboard())
        return
    if validation.missing_type:
        await set_user_state(
            ctx.user_id,
            "wait_channel_request_type",
            context=request_context(raw_text, prepared.parsed),
        )
        await ctx.fresh(validation.message, back_to_home_keyboard())
        return
    if validation.missing_phone:
        await set_user_state(
            ctx.user_id,
            "wait_channel_request_phone",
            context=request_context(raw_text, prepared.parsed),
        )
        await ctx.fresh(validation.message, back_to_home_keyboard())
        return
    await _finish_channel_request_preview(ctx, prepared, raw_text)


async def _handle_channel_request_text(ctx: MessageCtx) -> None:
    prepared = await prepare_channel_request(ctx.text)
    await _route_prepared_channel_request(ctx, prepared, ctx.text)


async def _handle_channel_request_phone(ctx: MessageCtx, state: dict) -> None:
    raw_text, parsed = parsed_from_context(state.get("context"))
    phone = normalize_phone(ctx.text)
    if parsed is not None and phone is not None:
        prepared = await prepare_from_parsed(replace(parsed, phone=phone))
        await _route_prepared_channel_request(ctx, prepared, raw_text or ctx.text)
        return
    if is_full_request_text(ctx.text):
        prepared = await prepare_channel_request(ctx.text)
        await _route_prepared_channel_request(ctx, prepared, ctx.text)
        return
    await ctx.fresh(
        "Не удалось распознать телефон. Пришли номер в формате +7 999 123-45-67 "
        "или отправь заявку заново целиком.",
        back_to_home_keyboard(),
    )


async def _handle_channel_request_type(ctx: MessageCtx, state: dict) -> None:
    raw_text, parsed = parsed_from_context(state.get("context"))
    request_type = request_type_from_text(ctx.text)
    if parsed is not None and request_type is not None:
        prepared = await prepare_from_parsed(replace(parsed, type=request_type))
        await _route_prepared_channel_request(ctx, prepared, raw_text or ctx.text)
        return
    if is_full_request_text(ctx.text):
        prepared = await prepare_channel_request(ctx.text)
        await _route_prepared_channel_request(ctx, prepared, ctx.text)
        return
    await ctx.fresh("Напиши «Груз» или «Транспорт».", back_to_home_keyboard())


async def _on_free_message(ctx: MessageCtx) -> None:
    """Не команда: состояние диалога решает, что делать с текстом, фото или вложением."""
    state = await get_user_state(ctx.user_id) or {}
    name, order_id = state.get("state"), state.get("order_id")
    channel_request_id = state.get("channel_request_id")
    bot_admin = is_bot_admin(ctx.user_id)

    if name == "wait_channel_request":
        await _handle_channel_request_text(ctx)
    elif name == "wait_channel_request_phone":
        await _handle_channel_request_phone(ctx, state)
    elif name == "wait_channel_request_type":
        await _handle_channel_request_type(ctx, state)
    elif name == "wait_channel_request_preview" and channel_request_id:
        await ctx.fresh(
            "Проверь готовый пост. Нажми «Опубликовать в канал» или «Написать заново».",
            channel_request_preview_keyboard(channel_request_id),
        )
    elif name == "wait_channel_admin_post" and await can_publish_channel_posts(ctx.user_id, ctx.client):
        await _handle_admin_channel_post(ctx)
    elif name == "wait_ttn_photo" and order_id:
        reply, kb = await handle_driver_photos(ctx.user_id, order_id, extract_image_urls(ctx.payload), ctx.client)
        await ctx.fresh(reply, kb)
    elif name == "wait_broadcast" and bot_admin and ctx.text:
        await clear_user_state(ctx.user_id)
        free_beta = await is_free_beta_mode()
        await ctx.fresh(await run_broadcast(ctx.text, ctx.client), admin_keyboard(free_beta))
    elif extract_image_urls(ctx.payload):
        await ctx.fresh(_UNSUPPORTED_PHOTO, keep_result_menu_keyboard())
    elif ctx.text:
        reply_text, kb = await _text_reply(ctx, name)
        await ctx.fresh(reply_text, kb)
    elif _has_attachments(ctx.payload):
        await ctx.fresh(_UNSUPPORTED_ATTACHMENT, keep_result_menu_keyboard())


async def _text_reply(ctx: MessageCtx, state_name: str | None) -> tuple[str, Keyboard]:
    waiting_inn = state_name == "wait_inn"
    if waiting_inn and is_order_text(ctx.text):
        await clear_user_state(ctx.user_id)
        return await build_calc_reply(ctx.user_id, ctx.text, ctx.tax)
    if waiting_inn or is_inn_text(ctx.text):
        if waiting_inn:
            await clear_user_state(ctx.user_id)
        return await build_inn_reply(ctx.user_id, ctx.text)
    return await build_calc_reply(ctx.user_id, ctx.text, ctx.tax)


def _has_attachments(payload: dict) -> bool:
    body = (payload.get("message") or {}).get("body")
    return isinstance(body, dict) and isinstance(body.get("attachments"), list) and bool(body["attachments"])


async def _on_message_created(payload: dict, max_client: MaxClient) -> None:
    if _is_channel_update(payload):
        return
    chat_id, user_id = extract_chat_id(payload), extract_user_id(payload)
    if chat_id is None or user_id is None:
        return
    tax = (await get_or_create_user(user_id))["tax_mode"]
    _, raw_text = extract_msg_body(payload)
    ctx = MessageCtx(chat_id, user_id, tax, raw_text, payload, max_client)
    lower = raw_text.lower()
    for prefix, command in _COMMANDS:
        if lower.startswith(prefix):
            await command(ctx)
            return
    await _on_free_message(ctx)


async def handle_update(payload: dict, max_client: MaxClient) -> None:
    update_type = payload.get("update_type")
    if update_type == "bot_started":
        await _on_bot_started(payload, max_client)
    elif update_type == "message_callback":
        await _handle_callback(payload, max_client)
    elif update_type == "message_created":
        await _on_message_created(payload, max_client)
