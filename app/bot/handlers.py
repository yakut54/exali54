"""MAX update routing for channel requests and admin posts."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, replace
from typing import Any
from uuid import uuid4

from bot.parsing.updates import (
    edit_or_send,
    extract_attachment_types,
    extract_chat_id,
    extract_chat_type,
    extract_image_urls,
    extract_msg_body,
    extract_start_payload,
    extract_user_id,
    send_fresh_menu,
)
from bot.transport.client import MaxClient
from bot.ui.keyboards import (
    admin_keyboard,
    back_to_home_keyboard,
    channel_admin_keyboard,
    channel_request_delete_keyboard,
    channel_request_edit_keyboard,
    channel_request_incomplete_keyboard,
    channel_request_preview_keyboard,
    main_menu_keyboard,
    my_requests_keyboard,
    publication_result_keyboard,
)
from config import settings
from services.admin import (
    StaleStateError,
    admin_callback,
    admin_panel_text,
    channel_admin_panel_text,
    queue_admin_channel_post,
)
from services.channel.admins import (
    bot_channel_permissions,
    can_bot_delete_channel_posts,
    can_bot_edit_channel_posts,
    can_publish_channel_posts,
    is_bot_admin,
    is_channel_admin,
)
from services.channel.outbox_enqueue import enqueue_channel_request_publication
from services.channel.outbox_mutations import (
    enqueue_channel_request_delete,
    enqueue_channel_request_edit,
)
from services.channel.outbox_store import (
    OutboxStateError,
    has_active_request_mutation,
    set_publication_notification,
)
from services.channel.publisher import ChannelConfigurationError, channel_request_keyboard_for
from services.channel.request_flow import (
    PreparedChannelRequest,
    attachments_from_context,
    is_full_request_text,
    parsed_from_context,
    prepare_channel_request,
    prepare_from_parsed,
    request_context,
    request_type_from_text,
)
from services.channel.request_management_store import (
    cancel_pending_edit,
    get_pending_edit,
    prepare_pending_edit,
)
from services.channel.request_media import stage_request_media
from services.channel.store import (
    ensure_channel_request_draft,
    get_channel_request,
    list_channel_requests,
    save_channel_request_draft,
    soft_delete_draft,
)
from services.channel.validation import normalize_phone
from services.media import MediaValidationError
from services.states import clear_user_state, get_user_state, set_user_state
from services.users import get_or_create_user

Keyboard = list[list[dict]]
logger = logging.getLogger("max-bot.handlers")

HOME_TEXT = (
    "**Ехали! • Грузы и транспорт**\n\n"
    "Чтобы опубликовать заявку, открой бота кнопкой под любым постом канала."
)

_CHANNEL_REQUEST_INTRO = (
    "Опиши заявку одним сообщением.\n\n"
    "Пример груза:\n"
    "«Апельсины 20 тонн, Новосибирск — Якутск на завтра, "
    "ставка 200 тыс, тел. 8-999-123-45-67»\n\n"
    "Пример транспорта:\n"
    "«Свободная фура 20т в Новосибирске, "
    "готов ехать на Москву, 8-999-123-45-67»\n\n"
    "Укажи телефон: 11 цифр с +7/8 или 10 цифр, начиная с 9. Он будет виден в посте.\n"
    "Необязательные детали можно не указывать."
)

_background: set[asyncio.Task[Any]] = set()


def _spawn(coro: Coroutine[Any, Any, Any]) -> None:
    task: asyncio.Task[Any] = asyncio.create_task(coro)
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


async def _publication_result_keyboard(
    user_id: int,
    max_client: MaxClient,
    request_id: int | None = None,
    *,
    can_edit: bool = True,
    can_delete: bool = True,
) -> Keyboard:
    bot_admin = is_bot_admin(user_id)
    can_admin = bot_admin or await is_channel_admin(user_id, max_client)
    return publication_result_keyboard(
        is_bot_admin=bot_admin,
        can_admin=can_admin,
        request_id=request_id,
        can_edit=can_edit,
        can_delete=can_delete,
    )


async def _revision_is_current(user_id: int, revision: int) -> bool:
    state = await get_user_state(user_id)
    return state is not None and state.get("revision") == revision


@dataclass(frozen=True)
class CallbackCtx:
    chat_id: int
    user_id: int
    mid: str | None
    old_text: str
    data: str
    client: MaxClient

    async def edit(self, text: str, kb: Keyboard) -> None:
        await edit_or_send(self.chat_id, self.user_id, self.mid, text, kb, self.client)

    async def fresh(self, text: str, kb: Keyboard, attachments: list[dict] | None = None) -> str | None:
        return await send_fresh_menu(self.chat_id, self.user_id, text, kb, self.client, attachments=attachments)


@dataclass(frozen=True)
class MessageCtx:
    chat_id: int
    user_id: int
    text: str
    payload: dict
    client: MaxClient
    revision: int = 0
    mid: str | None = None

    async def fresh(self, text: str, kb: Keyboard, attachments: list[dict] | None = None) -> str | None:
        return await send_fresh_menu(self.chat_id, self.user_id, text, kb, self.client, attachments=attachments)


async def _cb_home(ctx: CallbackCtx) -> None:
    await ctx.edit(HOME_TEXT, await _main_menu_keyboard(ctx.user_id, ctx.client))


async def _cb_admin_panel(ctx: CallbackCtx) -> None:
    bot_admin = is_bot_admin(ctx.user_id)
    if not bot_admin and not await is_channel_admin(ctx.user_id, ctx.client):
        return
    await clear_user_state(ctx.user_id)
    if bot_admin:
        await ctx.edit(admin_panel_text(), admin_keyboard())
    else:
        await ctx.edit(channel_admin_panel_text(), channel_admin_keyboard())


async def _cb_channel_request(ctx: CallbackCtx) -> None:
    await set_user_state(ctx.user_id, "wait_channel_request", context={"source": "menu"})
    await ctx.fresh(_CHANNEL_REQUEST_INTRO, back_to_home_keyboard())


async def _show_my_requests(ctx) -> None:
    requests = await list_channel_requests(ctx.user_id)
    if not requests:
        await ctx.fresh("У тебя пока нет заявок.", await _main_menu_keyboard(ctx.user_id, ctx.client))
        return
    await ctx.fresh("📋 **Мои заявки**\n\nВыбери заявку для просмотра и управления.", my_requests_keyboard(requests))


async def _show_request_view(ctx, request_id: int) -> None:
    request = await get_channel_request(request_id, ctx.user_id)
    if not request:
        await ctx.fresh("Заявка не найдена.", await _main_menu_keyboard(ctx.user_id, ctx.client))
        return
    if await has_active_request_mutation(request_id):
        await ctx.fresh("⏳ Изменение или удаление уже выполняется.", back_to_home_keyboard())
        return
    if request["status"] in {"draft", "ready", "failed"}:
        if request.get("formatted_text"):
            await ctx.fresh(
                request["formatted_text"],
                channel_request_preview_keyboard(request_id),
                attachments=request.get("attachments", []),
            )
        else:
            await ctx.fresh(
                "Черновик сохранён, но заявка ещё не готова к публикации.",
                channel_request_incomplete_keyboard(request_id),
                attachments=request.get("attachments", []),
            )
        return
    if request["status"] == "published":
        permissions = await bot_channel_permissions(ctx.client)
        reply = request.get("formatted_text") or "Опубликованная заявка"
        if request.get("url"):
            reply += f"\n\n{request['url']}"
        await ctx.fresh(
            reply,
            await _publication_result_keyboard(
                ctx.user_id,
                ctx.client,
                request_id,
                can_edit="edit" in permissions,
                can_delete="delete" in permissions,
            ),
            attachments=request.get("attachments", []),
        )
        return
    if request["status"] == "publishing":
        await ctx.fresh("⏳ Заявка публикуется.", back_to_home_keyboard())
        return
    await ctx.fresh("🗑 Заявка удалена.", await _main_menu_keyboard(ctx.user_id, ctx.client))


async def _ensure_draft_for_message(
    ctx: MessageCtx,
    state: dict,
    raw_text: str | None = None,
) -> tuple[int, list[dict], int]:
    request_id = state.get("channel_request_id")
    if request_id:
        request = await get_channel_request(request_id, ctx.user_id)
        if request and request["status"] in {"draft", "ready", "failed"}:
            attachments = attachments_from_context(state.get("context")) or request.get("attachments", [])
            image_urls = extract_image_urls(ctx.payload)
            if image_urls:
                staged = await stage_request_media(
                    request_id,
                    image_urls,
                    ctx.mid or uuid4().hex,
                    ctx.client,
                )
                attachments = list(attachments)
                for attachment in staged:
                    if attachment not in attachments:
                        attachments.append(attachment)
            return request_id, attachments, ctx.revision
    source_mid = ctx.mid or uuid4().hex
    creation_key = f"request:{ctx.user_id}:{source_mid}"
    request_id = await ensure_channel_request_draft(ctx.user_id, creation_key, raw_text or ctx.text)
    image_urls = extract_image_urls(ctx.payload)
    attachments = (
        await stage_request_media(request_id, image_urls, source_mid, ctx.client)
        if image_urls
        else attachments_from_context(state.get("context"))
    )
    revision = await set_user_state(
        ctx.user_id,
        "wait_channel_request",
        channel_request_id=request_id,
        context={"creation_key": creation_key, "attachments": attachments},
    )
    return request_id, attachments, revision


async def _finish_channel_request_preview(
    ctx: MessageCtx,
    request_id: int,
    prepared: PreparedChannelRequest,
    raw_text: str,
    attachments: list[dict],
) -> None:
    if prepared.parsed is None or prepared.formatted_text is None or prepared.metrics is None:
        logger.error("Prepared channel request is incomplete")
        await ctx.fresh("⚠️ Не удалось подготовить заявку. Отправь её ещё раз.", back_to_home_keyboard())
        return
    saved = await save_channel_request_draft(
        request_id,
        ctx.user_id,
        raw_text,
        prepared.parsed,
        prepared.formatted_text,
        prepared.metrics,
        attachments,
    )
    if not saved:
        await ctx.fresh("⚠️ Эту заявку уже нельзя изменить.", back_to_home_keyboard())
        return
    await set_user_state(ctx.user_id, "wait_channel_request_preview", channel_request_id=request_id)
    await ctx.fresh(
        prepared.formatted_text,
        channel_request_preview_keyboard(request_id),
        attachments=attachments,
    )


async def _publish_channel_request_callback(ctx: CallbackCtx, request_id: int) -> None:
    request = await get_channel_request(request_id, ctx.user_id)
    if not request:
        await ctx.fresh("⚠️ Черновик заявки не найден.", back_to_home_keyboard())
        return
    if request["status"] == "published":
        reply = "✅ Эта заявка уже опубликована."
        if request.get("url"):
            reply += f"\n{request['url']}"
        await ctx.fresh(
            reply,
            await _publication_result_keyboard(ctx.user_id, ctx.client, request_id),
            attachments=request.get("attachments", []),
        )
        return
    if not settings.channel_configured or settings.MAX_CHANNEL_ID is None:
        await ctx.fresh("⚠️ Проверь MAX_CHANNEL_ID и MAX_BOT_USERNAME.", back_to_home_keyboard())
        return

    try:
        buttons = channel_request_keyboard_for(ctx.client)
        queued = await enqueue_channel_request_publication(
            request_id,
            ctx.user_id,
            channel_chat_id=settings.MAX_CHANNEL_ID,
            text=request["formatted_text"],
            buttons=buttons,
            attachments=request.get("attachments", []),
        )
    except ChannelConfigurationError:
        logger.exception("Channel publication is not configured")
        await ctx.fresh("⚠️ Проверь MAX_CHANNEL_ID и MAX_BOT_USERNAME.", back_to_home_keyboard())
        return
    except Exception:
        logger.exception("Failed to queue channel request %s", request_id)
        await ctx.fresh("⚠️ Не удалось поставить заявку в очередь. Попробуй снова.", back_to_home_keyboard())
        return

    await clear_user_state(ctx.user_id)
    if queued is None:
        await ctx.fresh("⚠️ Эту заявку уже нельзя опубликовать.", back_to_home_keyboard())
    elif queued.status in ("pending", "sending"):
        message = "⏳ Заявка поставлена в очередь на публикацию."
        queued_mid = await ctx.fresh(message, [])
        if queued.outbox_id and queued_mid:
            try:
                await set_publication_notification(queued.outbox_id, queued_mid, message)
            except Exception:
                logger.exception("Failed to attach notification target for outbox %s", queued.outbox_id)
    elif queued.status in ("sent", "published"):
        reply = "✅ Эта заявка уже опубликована."
        if queued.url:
            reply += f"\n{queued.url}"
        await ctx.fresh(
            reply,
            await _publication_result_keyboard(ctx.user_id, ctx.client, request_id),
            attachments=request.get("attachments", []),
        )
    elif queued.status == "uncertain":
        await ctx.fresh(
            "⚠️ Результат предыдущей публикации неопределён. Повторно не отправляй — админ проверит канал.",
            await _publication_result_keyboard(ctx.user_id, ctx.client),
        )
    else:
        await ctx.fresh("⚠️ Публикация не удалась. Отправь заявку заново.", back_to_home_keyboard())


async def _start_request_edit(ctx: CallbackCtx, request_id: int) -> None:
    request = await get_channel_request(request_id, ctx.user_id)
    if not request or request["status"] not in {"draft", "ready", "failed", "published"}:
        await ctx.fresh("⚠️ Эту заявку уже нельзя изменить.", back_to_home_keyboard())
        return
    if await has_active_request_mutation(request_id):
        await ctx.fresh("⏳ Сначала дождись завершения текущей операции.", back_to_home_keyboard())
        return
    if request["status"] == "published" and not await can_bot_edit_channel_posts(ctx.client):
        await ctx.fresh(
            "⚠️ У бота нет права MAX `edit` на канал. Проверь права администратора.",
            back_to_home_keyboard(),
        )
        return
    await set_user_state(
        ctx.user_id,
        "wait_channel_request_edit",
        channel_request_id=request_id,
    )
    await ctx.fresh(
        "Пришли новый текст заявки и фото, если нужны. Фото из старой версии будут заменены.",
        back_to_home_keyboard(),
    )


async def _handle_channel_request_edit(ctx: MessageCtx, state: dict) -> None:
    request_id = state.get("channel_request_id")
    if not request_id or not ctx.text.strip():
        await ctx.fresh("Пришли текст заявки. Фото можно приложить к нему.", back_to_home_keyboard())
        return
    request = await get_channel_request(request_id, ctx.user_id)
    if not request or request["status"] not in {"draft", "ready", "failed", "published"}:
        await ctx.fresh("⚠️ Эту заявку уже нельзя изменить.", back_to_home_keyboard())
        return
    prepared = await prepare_channel_request(ctx.text, ctx.user_id)
    if not prepared.validation.ok:
        await ctx.fresh(prepared.validation.message or "⚠️ Проверь заявку.", back_to_home_keyboard())
        return
    if prepared.parsed is None or prepared.formatted_text is None or prepared.metrics is None:
        await ctx.fresh("⚠️ Не удалось подготовить изменения.", back_to_home_keyboard())
        return
    try:
        attachments = await stage_request_media(
            request_id,
            extract_image_urls(ctx.payload),
            ctx.mid or uuid4().hex,
            ctx.client,
        )
    except MediaValidationError as exc:
        logger.warning("Failed to stage media for request %s: %s", request_id, exc)
        await ctx.fresh(
            "⚠️ Не удалось обработать фото. Подойдут JPEG, PNG, WebP, AVIF или GIF до 10 МБ. "
            "Пришли заявку ещё раз.",
            back_to_home_keyboard(),
        )
        return
    if request["status"] == "published":
        revision = await prepare_pending_edit(
            request_id,
            ctx.user_id,
            ctx.text,
            prepared.parsed,
            prepared.formatted_text,
            prepared.metrics,
            attachments,
        )
        if revision is None:
            await ctx.fresh("⚠️ Сначала дождись завершения предыдущей операции.", back_to_home_keyboard())
            return
        await set_user_state(
            ctx.user_id,
            "wait_channel_request_edit_preview",
            channel_request_id=request_id,
            context={"pending_revision": revision},
        )
        await ctx.fresh(
            prepared.formatted_text,
            channel_request_edit_keyboard(request_id, revision),
            attachments=attachments,
        )
        return
    saved = await save_channel_request_draft(
        request_id,
        ctx.user_id,
        ctx.text,
        prepared.parsed,
        prepared.formatted_text,
        prepared.metrics,
        attachments,
    )
    if not saved:
        await ctx.fresh("⚠️ Эту заявку уже нельзя изменить.", back_to_home_keyboard())
        return
    await set_user_state(ctx.user_id, "wait_channel_request_preview", channel_request_id=request_id)
    await ctx.fresh(
        prepared.formatted_text,
        channel_request_preview_keyboard(request_id),
        attachments=attachments,
    )


async def _save_published_edit(ctx: CallbackCtx, request_id: int, revision: int) -> None:
    pending = await get_pending_edit(request_id, ctx.user_id)
    if not pending or pending["pending_edit_revision"] != revision:
        await ctx.fresh("⚠️ Изменения устарели. Открой заявку заново.", back_to_home_keyboard())
        return
    if not settings.channel_configured or settings.MAX_CHANNEL_ID is None:
        await ctx.fresh("⚠️ Проверь MAX_CHANNEL_ID и MAX_BOT_USERNAME.", back_to_home_keyboard())
        return
    if not await can_bot_edit_channel_posts(ctx.client):
        await ctx.fresh(
            "⚠️ У бота нет права MAX `edit` на канал. Проверь права администратора.",
            back_to_home_keyboard(),
        )
        return
    try:
        buttons = channel_request_keyboard_for(ctx.client)
        queued = await enqueue_channel_request_edit(
            request_id,
            ctx.user_id,
            channel_chat_id=settings.MAX_CHANNEL_ID,
            buttons=buttons,
        )
    except ChannelConfigurationError:
        await ctx.fresh("⚠️ Проверь MAX_CHANNEL_ID и MAX_BOT_USERNAME.", back_to_home_keyboard())
        return
    except OutboxStateError:
        await ctx.fresh("⏳ Слишком много операций в очереди. Попробуй позже.", back_to_home_keyboard())
        return
    except Exception:
        logger.exception("Failed to queue edit for request %s", request_id)
        await ctx.fresh("⚠️ Не удалось поставить изменения в очередь. Попробуй снова.", back_to_home_keyboard())
        return
    if queued is None:
        await ctx.fresh("⚠️ Изменения устарели или заявку уже изменить нельзя.", back_to_home_keyboard())
        return
    if queued.status in {"pending", "sending"}:
        await clear_user_state(ctx.user_id)
        message = "⏳ Изменения поставлены в очередь."
        queued_mid = await ctx.fresh(message, [])
        if queued.outbox_id and queued_mid:
            await set_publication_notification(queued.outbox_id, queued_mid, message)
    elif queued.status == "sent":
        await clear_user_state(ctx.user_id)
        await ctx.fresh("✅ Изменения уже сохранены в канале.", back_to_home_keyboard())
    elif queued.status == "uncertain":
        await clear_user_state(ctx.user_id)
        await ctx.fresh(
            "⚠️ Результат изменения неопределён. Повторно не отправляй — админ проверит канал.",
            back_to_home_keyboard(),
        )
    else:
        await clear_user_state(ctx.user_id)
        await ctx.fresh(
            "⚠️ Не удалось сохранить изменения. Опубликованная версия осталась без изменений.",
            back_to_home_keyboard(),
        )


async def _cancel_published_edit(ctx: CallbackCtx, request_id: int, revision: int) -> None:
    await cancel_pending_edit(request_id, ctx.user_id, revision)
    await clear_user_state(ctx.user_id)
    await _show_request_view(ctx, request_id)


async def _request_delete(ctx: CallbackCtx, request_id: int) -> None:
    request = await get_channel_request(request_id, ctx.user_id)
    if not request or request["status"] not in {"draft", "ready", "failed", "published"}:
        await ctx.fresh("⚠️ Эту заявку уже нельзя удалить.", back_to_home_keyboard())
        return
    if await has_active_request_mutation(request_id):
        await ctx.fresh("⏳ Сначала дождись завершения текущей операции.", back_to_home_keyboard())
        return
    if request["status"] == "published" and not await can_bot_delete_channel_posts(ctx.client):
        await ctx.fresh(
            "⚠️ У бота нет права MAX `delete` на канал. Проверь права администратора.",
            back_to_home_keyboard(),
        )
        return
    text = (
        "Удалить пост из канала? Это нельзя отменить."
        if request["status"] == "published"
        else "Удалить черновик? Пост в канал не публиковался."
    )
    await ctx.fresh(text, channel_request_delete_keyboard(request_id))


async def _confirm_request_delete(ctx: CallbackCtx, request_id: int) -> None:
    request = await get_channel_request(request_id, ctx.user_id)
    if not request:
        await ctx.fresh("Заявка не найдена.", back_to_home_keyboard())
        return
    if request["status"] in {"draft", "ready", "failed"}:
        if not await soft_delete_draft(request_id, ctx.user_id):
            await ctx.fresh("⚠️ Не удалось удалить черновик.", back_to_home_keyboard())
            return
        await clear_user_state(ctx.user_id)
        await ctx.fresh("🗑 Черновик удалён.", await _main_menu_keyboard(ctx.user_id, ctx.client))
        return
    if request["status"] == "published":
        if not settings.channel_configured or settings.MAX_CHANNEL_ID is None:
            await ctx.fresh("⚠️ Проверь MAX_CHANNEL_ID.", back_to_home_keyboard())
            return
        if await has_active_request_mutation(request_id):
            await ctx.fresh("⏳ Сначала дождись завершения текущей операции.", back_to_home_keyboard())
            return
        if not await can_bot_delete_channel_posts(ctx.client):
            await ctx.fresh(
                "⚠️ У бота нет права MAX `delete` на канал. Проверь права администратора.",
                back_to_home_keyboard(),
            )
            return
        try:
            queued = await enqueue_channel_request_delete(
                request_id,
                ctx.user_id,
                channel_chat_id=settings.MAX_CHANNEL_ID,
            )
        except ChannelConfigurationError:
            await ctx.fresh("⚠️ Проверь MAX_CHANNEL_ID.", back_to_home_keyboard())
            return
        except OutboxStateError:
            await ctx.fresh("⏳ Слишком много операций в очереди. Попробуй позже.", back_to_home_keyboard())
            return
        except Exception:
            logger.exception("Failed to queue deletion for request %s", request_id)
            await ctx.fresh("⚠️ Не удалось поставить удаление в очередь. Попробуй снова.", back_to_home_keyboard())
            return
        if queued is None:
            await ctx.fresh("⚠️ Заявку уже нельзя удалить или операция уже выполняется.", back_to_home_keyboard())
            return
        if queued.status in {"pending", "sending"}:
            await clear_user_state(ctx.user_id)
            message = "⏳ Удаление поставлено в очередь."
            queued_mid = await ctx.fresh(message, [])
            if queued.outbox_id and queued_mid:
                await set_publication_notification(queued.outbox_id, queued_mid, message)
        elif queued.status == "sent":
            await clear_user_state(ctx.user_id)
            await ctx.fresh("✅ Пост уже удалён из канала.", back_to_home_keyboard())
        elif queued.status == "uncertain":
            await clear_user_state(ctx.user_id)
            await ctx.fresh(
                "⚠️ Результат удаления неопределён. Повторно не отправляй — админ проверит канал.",
                back_to_home_keyboard(),
            )
        else:
            await clear_user_state(ctx.user_id)
            await ctx.fresh(
                "⚠️ Не удалось удалить пост. Он остался в канале.",
                back_to_home_keyboard(),
            )
        return
    await ctx.fresh("⚠️ Сейчас заявку удалить нельзя.", back_to_home_keyboard())


async def _cb_channel_action(ctx: CallbackCtx) -> None:
    parts = ctx.data.split(":")
    if len(parts) < 3 or parts[0] != "channel" or not parts[2].isdigit():
        return
    request_id = int(parts[2])
    action = parts[1]
    if action == "publish":
        await _publish_channel_request_callback(ctx, request_id)
    elif action in {"edit", "rewrite"}:
        await _start_request_edit(ctx, request_id)
    elif action == "delete":
        await _request_delete(ctx, request_id)
    elif action == "delete_confirm":
        await _confirm_request_delete(ctx, request_id)
    elif action == "delete_cancel":
        await _show_request_view(ctx, request_id)
    elif action in {"edit_save", "edit_cancel"} and len(parts) == 4 and parts[3].isdigit():
        revision = int(parts[3])
        if action == "edit_save":
            await _save_published_edit(ctx, request_id, revision)
        else:
            await _cancel_published_edit(ctx, request_id, revision)


async def _cb_requests(ctx: CallbackCtx) -> None:
    parts = ctx.data.split(":")
    if len(parts) == 3 and parts[0] == "requests" and parts[1] == "view" and parts[2].isdigit():
        await _show_request_view(ctx, int(parts[2]))


async def _cb_admin(ctx: CallbackCtx) -> None:
    if ctx.data == "admin:channel_post":
        if not await can_publish_channel_posts(ctx.user_id, ctx.client):
            return
    elif not is_bot_admin(ctx.user_id):
        return
    reply, kb = await admin_callback(ctx.user_id, ctx.data)
    await ctx.edit(reply, kb)


CallbackHandler = Callable[[CallbackCtx], Awaitable[None]]

_CALLBACK_EXACT: dict[str, CallbackHandler] = {
    "screen:home_new": _cb_home,
    "screen:home": _cb_home,
    "screen:admin": _cb_admin_panel,
    "screen:channel_request": _cb_channel_request,
    "screen:my_requests": _show_my_requests,
}
_CALLBACK_PREFIX: tuple[tuple[str, CallbackHandler], ...] = (
    ("channel:", _cb_channel_action),
    ("admin:", _cb_admin),
    ("requests:", _cb_requests),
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
    data = cb.get("payload", "")
    if not isinstance(data, str):
        return
    mid, old_text = extract_msg_body(payload)
    cb_id = cb.get("callback_id") if isinstance(cb.get("callback_id"), str) else None
    await get_or_create_user(user_id)
    state = await get_user_state(user_id)
    active_mid = state.get("last_mid") if state else None
    sensitive = data.startswith(("channel:", "admin:"))
    if (active_mid and mid != active_mid) or (sensitive and (not active_mid or mid != active_mid)):
        if cb_id:
            await max_client.answer_callback(cb_id, notification="Экран устарел")
        logger.info("Stale callback ignored for user %s", user_id)
        return
    if cb_id:
        _spawn(max_client.answer_callback(cb_id, notification="⏳"))
    handler = _resolve_callback(data)
    if handler is None:
        return
    await handler(CallbackCtx(chat_id, user_id, mid, old_text, data, max_client))


async def _on_bot_started(payload: dict, max_client: MaxClient) -> None:
    if _is_channel_update(payload):
        return
    chat_id, user_id = extract_chat_id(payload), extract_user_id(payload)
    if user_id is None:
        return
    await get_or_create_user(user_id)
    if extract_start_payload(payload) == "new_request":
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
    await send_fresh_menu(
        chat_id,
        user_id,
        HOME_TEXT,
        await _main_menu_keyboard(user_id, max_client),
        max_client,
        direct_uid=user_id,
    )


async def _cmd_start(ctx: MessageCtx) -> None:
    await clear_user_state(ctx.user_id)
    await ctx.fresh(HOME_TEXT, await _main_menu_keyboard(ctx.user_id, ctx.client))


async def _cmd_my_requests(ctx: MessageCtx) -> None:
    await _show_my_requests(ctx)


async def _cmd_admin(ctx: MessageCtx) -> None:
    bot_admin = is_bot_admin(ctx.user_id)
    if not bot_admin and not await is_channel_admin(ctx.user_id, ctx.client):
        return
    await clear_user_state(ctx.user_id)
    if bot_admin:
        await ctx.fresh(admin_panel_text(), admin_keyboard())
    else:
        await ctx.fresh(channel_admin_panel_text(), channel_admin_keyboard())


_COMMANDS: tuple[tuple[str, Callable[[MessageCtx], Awaitable[None]]], ...] = (
    ("/start", _cmd_start),
    ("/my_requests", _cmd_my_requests),
    ("/admin", _cmd_admin),
)


async def _handle_admin_channel_post(ctx: MessageCtx) -> None:
    image_urls = extract_image_urls(ctx.payload)
    attachment_types = extract_attachment_types(ctx.payload)
    if not ctx.text.strip() and not image_urls and not attachment_types:
        return
    if any(kind != "image" for kind in attachment_types):
        await ctx.fresh(
            "⚠️ Можно публиковать только текст и изображения.\n"
            "Убери файлы, голосовые, стикеры и другие вложения.",
            back_to_home_keyboard(),
        )
        return
    if not ctx.text.strip() and not image_urls:
        await ctx.fresh("⚠️ Не удалось прочитать изображение. Пришли фото ещё раз.", back_to_home_keyboard())
        return
    mid, _ = extract_msg_body(ctx.payload)
    if not mid:
        await ctx.fresh("⚠️ Не удалось определить сообщение. Отправь пост ещё раз.", back_to_home_keyboard())
        return
    try:
        queued = await queue_admin_channel_post(
            ctx.user_id,
            f"admin-message:{ctx.chat_id}:{mid}",
            ctx.text,
            image_urls,
            ctx.client,
            expected_revision=ctx.revision,
        )
    except StaleStateError:
        return
    except ChannelConfigurationError:
        logger.exception("Channel publication is not configured")
        await ctx.fresh("⚠️ Проверь MAX_CHANNEL_ID и MAX_BOT_USERNAME.", back_to_home_keyboard())
        return
    except Exception:
        logger.exception("Failed to queue admin channel post")
        await ctx.fresh("⚠️ Не удалось поставить пост в очередь. Проверь логи сервера.", back_to_home_keyboard())
        return

    if queued.status in ("pending", "sending"):
        reply = "⏳ Пост поставлен в очередь на публикацию."
        queued_mid = await ctx.fresh(reply, [])
        if queued.outbox_id and queued_mid:
            try:
                await set_publication_notification(queued.outbox_id, queued_mid, reply)
            except Exception:
                logger.exception("Failed to attach notification target for outbox %s", queued.outbox_id)
        return
    elif queued.status in ("sent", "published"):
        reply = "✅ Пост уже опубликован в канале."
        if queued.url:
            reply += f"\n{queued.url}"
    elif queued.status == "uncertain":
        reply = "⚠️ Результат публикации неопределён. Повторно не отправляй — админ проверит канал."
    else:
        reply = "⚠️ Публикация не удалась. Проверь логи сервера."
    await ctx.fresh(reply, await _publication_result_keyboard(ctx.user_id, ctx.client))


async def _route_prepared_channel_request(
    ctx: MessageCtx,
    request_id: int,
    prepared: PreparedChannelRequest,
    raw_text: str,
    attachments: list[dict],
) -> None:
    if not await _revision_is_current(ctx.user_id, ctx.revision):
        return
    validation = prepared.validation
    message = validation.message or "⚠️ Проверь заявку и отправь её ещё раз."
    parsed = prepared.parsed
    if validation.parse_failed or validation.missing_content or parsed is None:
        await save_channel_request_draft(
            request_id,
            ctx.user_id,
            raw_text,
            parsed,
            prepared.formatted_text,
            prepared.metrics,
            attachments,
            status="draft",
        )
        await set_user_state(
            ctx.user_id,
            "wait_channel_request",
            channel_request_id=request_id,
            context=request_context(raw_text, parsed, attachments) if parsed else {"attachments": attachments},
        )
        await ctx.fresh(message, back_to_home_keyboard())
        return
    if validation.missing_type:
        await save_channel_request_draft(
            request_id,
            ctx.user_id,
            raw_text,
            parsed,
            prepared.formatted_text,
            prepared.metrics,
            attachments,
            status="draft",
        )
        await set_user_state(
            ctx.user_id,
            "wait_channel_request_type",
            channel_request_id=request_id,
            context=request_context(raw_text, parsed, attachments),
        )
        await ctx.fresh(message, back_to_home_keyboard())
        return
    if validation.missing_phone:
        await save_channel_request_draft(
            request_id,
            ctx.user_id,
            raw_text,
            parsed,
            prepared.formatted_text,
            prepared.metrics,
            attachments,
            status="draft",
        )
        await set_user_state(
            ctx.user_id,
            "wait_channel_request_phone",
            channel_request_id=request_id,
            context=request_context(raw_text, parsed, attachments),
        )
        await ctx.fresh(message, back_to_home_keyboard())
        return
    await _finish_channel_request_preview(ctx, request_id, prepared, raw_text, attachments)


async def _handle_channel_request_phone(ctx: MessageCtx, state: dict) -> None:
    raw_text, parsed = parsed_from_context(state.get("context"))
    phone = normalize_phone(ctx.text)
    if parsed is not None and phone is not None:
        request_id, attachments, revision = await _ensure_draft_for_message(ctx, state, raw_text)
        ctx = replace(ctx, revision=revision)
        await _route_prepared_channel_request(
            ctx,
            request_id,
            await prepare_from_parsed(replace(parsed, phone=phone)),
            raw_text or ctx.text,
            attachments,
        )
        return
    if is_full_request_text(ctx.text):
        request_id, attachments, revision = await _ensure_draft_for_message(ctx, state)
        ctx = replace(ctx, revision=revision)
        await _route_prepared_channel_request(
            ctx,
            request_id,
            await prepare_channel_request(ctx.text, ctx.user_id),
            ctx.text,
            attachments,
        )
        return
    await ctx.fresh(
        "Не удалось распознать телефон. Нужно 11 цифр с +7/8 или 10 цифр, начиная с 9. "
        "Пример: +7 XXX XXX-XX-XX. Или отправь заявку заново целиком.",
        back_to_home_keyboard(),
    )


async def _handle_channel_request_type(ctx: MessageCtx, state: dict) -> None:
    raw_text, parsed = parsed_from_context(state.get("context"))
    request_type = request_type_from_text(ctx.text)
    if parsed is not None and request_type is not None:
        request_id, attachments, revision = await _ensure_draft_for_message(ctx, state, raw_text)
        ctx = replace(ctx, revision=revision)
        await _route_prepared_channel_request(
            ctx,
            request_id,
            await prepare_from_parsed(replace(parsed, type=request_type)),
            raw_text or ctx.text,
            attachments,
        )
        return
    if is_full_request_text(ctx.text):
        request_id, attachments, revision = await _ensure_draft_for_message(ctx, state)
        ctx = replace(ctx, revision=revision)
        await _route_prepared_channel_request(
            ctx,
            request_id,
            await prepare_channel_request(ctx.text, ctx.user_id),
            ctx.text,
            attachments,
        )
        return
    await ctx.fresh("Напиши «Груз» или «Транспорт».", back_to_home_keyboard())


async def _on_free_message(ctx: MessageCtx) -> None:
    state = await get_user_state(ctx.user_id) or {}
    ctx = replace(ctx, revision=state.get("revision", 0))
    name = state.get("state")
    request_id = state.get("channel_request_id")

    if name in {
        "wait_channel_request",
        "wait_channel_request_phone",
        "wait_channel_request_type",
        "wait_channel_request_edit",
    } and any(kind != "image" for kind in extract_attachment_types(ctx.payload)):
        await ctx.fresh(
            "⚠️ К заявке можно приложить только изображения. "
            "Убери файлы, голосовые, стикеры и другие вложения.",
            back_to_home_keyboard(),
        )
        return

    if name == "wait_channel_request":
        try:
            draft_id, attachments, revision = await _ensure_draft_for_message(ctx, state)
        except MediaValidationError:
            await ctx.fresh("⚠️ Не удалось обработать фото. Пришли заявку ещё раз.", back_to_home_keyboard())
            return
        ctx = replace(ctx, revision=revision)
        await _route_prepared_channel_request(
            ctx,
            draft_id,
            await prepare_channel_request(ctx.text, ctx.user_id),
            ctx.text,
            attachments,
        )
    elif name == "wait_channel_request_phone":
        await _handle_channel_request_phone(ctx, state)
    elif name == "wait_channel_request_type":
        await _handle_channel_request_type(ctx, state)
    elif name == "wait_channel_request_edit":
        await _handle_channel_request_edit(ctx, state)
    elif name == "wait_channel_request_edit_preview" and request_id:
        pending = await get_pending_edit(request_id, ctx.user_id)
        if pending:
            await ctx.fresh(
                pending["pending_edit"]["formatted_text"],
                channel_request_edit_keyboard(request_id, pending["pending_edit_revision"]),
                attachments=pending["pending_edit"]["attachments"],
            )
        else:
            await ctx.fresh("⚠️ Изменения устарели.", back_to_home_keyboard())
    elif name == "wait_channel_request_preview" and request_id:
        request = await get_channel_request(request_id, ctx.user_id)
        await ctx.fresh(
            "Проверь готовый пост. Можно опубликовать, изменить или удалить черновик.",
            channel_request_preview_keyboard(request_id),
            attachments=request.get("attachments", []) if request else [],
        )
    elif name == "wait_channel_admin_post" and await can_publish_channel_posts(ctx.user_id, ctx.client):
        await _handle_admin_channel_post(ctx)
    elif ctx.text:
        await ctx.fresh(HOME_TEXT, await _main_menu_keyboard(ctx.user_id, ctx.client))
    elif extract_image_urls(ctx.payload) or _has_attachments(ctx.payload):
        await ctx.fresh("Пришли заявку текстом.", back_to_home_keyboard())


def _has_attachments(payload: dict) -> bool:
    body = (payload.get("message") or {}).get("body")
    return isinstance(body, dict) and isinstance(body.get("attachments"), list) and bool(body["attachments"])


async def _on_message_created(payload: dict, max_client: MaxClient) -> None:
    if _is_channel_update(payload):
        return
    chat_id, user_id = extract_chat_id(payload), extract_user_id(payload)
    if chat_id is None or user_id is None:
        return
    await get_or_create_user(user_id)
    mid, text = extract_msg_body(payload)
    ctx = MessageCtx(chat_id, user_id, text, payload, max_client, mid=mid)
    for prefix, command in _COMMANDS:
        if text.lower().startswith(prefix):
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
