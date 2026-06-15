import asyncio
import contextlib
import os

from aiogram import Bot, F
from aiogram.enums import ParseMode, ChatMemberStatus
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile,CallbackQuery
from g4f.requests import aiohttp
import re
from aiogram.types import Message

from channel import channel_url_from_username
from config import MAX_IMAGE_PROMPT, IMAGE, CHANNEL_USERNAME, ADMIN_ID, PHOTO_PATH
from handlers import active_chats, button_handler, logger, is_english, set_commands_menu, \
    send_welcome_with_photo, BUTTON_TO_COMMAND
from keyboards.inline import  make_back_inline, make_welcome_inline
from services.gpt import ask_free_gpt, ask_free_gpt_stream
from services.image import ask_free_image, translate_prompt, ask_free_pollinations
from texts.welcome import WELCOME_TEXT
from utils.limits import check_limit
from utils.md_html import md_to_telegram_html, split_for_telegram, balance_tags, safe_truncate, strip_html
from utils.memory import get_private_history, reset_private_history, add_private_message, _system_for
from aiogram.filters import Command
from dotenv import load_dotenv
import os
import glob
import html
import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Optional

from aiogram import Router, types
from aiogram.filters import Command
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, CallbackQuery, FSInputFile

import yt_dlp


load_dotenv()
USDT=os.getenv("USDT")
TON=os.getenv("TON")

router = Router()





@router.message(Command("start"))  # срабатывает всегда, независимо от состояния
async def start_handler(message: Message, bot: Bot, state: FSMContext):
    # Сброс текущего состояния (если нужно)
    await state.clear()

    await set_commands_menu(bot)

    user_id = message.from_user.id

    # Admin always bypasses
    if ADMIN_ID and user_id == ADMIN_ID:
        await send_welcome_with_photo(message, bot)
        return

    if not CHANNEL_USERNAME:
        await send_welcome_with_photo(message, bot)
        return

    subscribe_keyboard = make_subscribe_keyboard()
    try:
        member = await bot.get_chat_member(chat_id=CHANNEL_USERNAME, user_id=user_id)
        if member.status in {ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR}:
            await send_welcome_with_photo(message, bot)
        else:
            raise Exception("Не подписан")
    except Exception as e:
        logger.warning(f"Пользователь {user_id} не подписан или ошибка: {e}")
        await message.answer(
            "❌ Для использования бота нужно подписаться на канал.\n\n"
            "📢 Подпишитесь и нажмите кнопку ниже, чтобы продолжить.",
            reply_markup=subscribe_keyboard,
        )

# --- Вспомогательная функция проверки подписки ---
from aiogram import BaseMiddleware
from aiogram import Bot

# Проверка подписки
async def is_subscribed(bot: Bot, user_id: int, channel_username: str) -> bool:
    try:
        member = await bot.get_chat_member(channel_username, user_id)
        return member.status in {
            ChatMemberStatus.MEMBER,
            ChatMemberStatus.ADMINISTRATOR,
            ChatMemberStatus.CREATOR,
        }
    except Exception as e:
        logger.warning(f"Ошибка проверки подписки {user_id}: {e}")
        return False

# Кнопка проверки подписки
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

# key = user_id, value = async handler + event + data
pending_commands: dict[int, tuple] = {}

def make_subscribe_keyboard(command_name: str = "default") -> InlineKeyboardMarkup:
    rows = []

    # Ссылка на канал
    url = channel_url_from_username(CHANNEL_USERNAME)  # должна возвращать "https://t.me/..."
    if url:
        rows.append([InlineKeyboardButton(text="📢 Перейти в канал", url=url)])

    # Кнопка с callback_data, которая хранит команду
    rows.append([InlineKeyboardButton(text="✅ Проверить подписку", callback_data=f"check_sub:{command_name}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
# Middleware
from aiogram.types import Message, CallbackQuery

class SubscriptionMiddleware(BaseMiddleware):
    def __init__(self, channel_username: str):
        super().__init__()
        self.channel_username = channel_username

    async def __call__(self, handler, event, data):
        bot: Bot = data["bot"]

        # Разрешаем админу всё (без проверки подписки)
        if isinstance(event, Message) and event.from_user.id == ADMIN_ID:
            return await handler(event, data)
        if isinstance(event, CallbackQuery) and event.from_user.id == ADMIN_ID:
            return await handler(event, data)

        # Разрешаем группы (как у вас было)
        if hasattr(event, "chat") and getattr(event.chat, "type", None) in {"group", "supergroup"}:
            return await handler(event, data)

        # Разрешаем callback'и check_sub, dl:, preview (как было)
        if isinstance(event, CallbackQuery) and event.data and (
            event.data.startswith("check_sub:")
            or event.data.startswith("dl:")
            or event.data == "preview"
        ):
            return await handler(event, data)

        # --- КРИТИЧЕСКОЕ ИЗМЕНЕНИЕ ---
        # Если это команда (сообщение, текст начинается с "/"), не блокируем её.
        # Это позволяет /download корректно устанавливаться в FSM и продолжать работу.
        if isinstance(event, Message) and event.text:
            text = (event.text or "").strip()
            if text.startswith("/"):
                return await handler(event, data)

        # Проверка подписки для обычных личных сообщений
        if isinstance(event, Message) and not await is_subscribed(bot, event.from_user.id, self.channel_username):
            await event.answer(
                "⚠️ Для использования бота подпишитесь на наш канал и попробуйте снова.",
                reply_markup=make_subscribe_keyboard()
            )
            # НЕ сохраняем/не пытаемся поздно рестартовать обработчик — это ненадёжно для FSM.
            # Просто просим пользователя повторить команду после подписки.
            return

        return await handler(event, data)

@router.callback_query(F.data.startswith("check_sub"))
async def check_subscription_callback(callback: CallbackQuery, bot: Bot):
    user_id = callback.from_user.id

    # Проверяем подписку
    if not await is_subscribed(bot, user_id, CHANNEL_USERNAME):
        await callback.answer(
            "❌ Подписка не обнаружена. Подпишитесь на канал и попробуйте снова.",
            show_alert=True
        )
        return

    # Подписка подтверждена
    await callback.answer("✅ Подписка подтверждена!", show_alert=True)

    # Удаляем сообщение с кнопкой после успешной проверки
    if callback.message:
        await callback.message.delete()

    # Исполняем замороженную команду, если она была
    if user_id in pending_commands:
        handler, event, data = pending_commands.pop(user_id)
        await handler(event, data)

@router.callback_query(F.data == "show_commands")
async def show_commands_callback(callback: CallbackQuery):
    text = (
        """<b>📋 Доступные команды:</b>\n
<b>Чат:</b>
/start — перезапуск бота
/chat — начать чат
/angry — злой режим
/image — генерация изображений
/image_special — генерация изображений 🤨
/donate — помощь проекту
/help — инструкция
/about — о боте\n
<b>Группы:</b>
/ask — задать вопрос
"""
    )
    await callback.message.edit_caption(
        caption=text,
        reply_markup=make_back_inline(),
        parse_mode=ParseMode.HTML
    )
    await callback.answer()

@router.callback_query(F.data == "back_to_welcome")
async def back_to_welcome_callback(callback: CallbackQuery):
    await callback.message.edit_caption(
        caption=WELCOME_TEXT,
        reply_markup=make_welcome_inline(),
        parse_mode="MarkdownV2"
    )
    await callback.answer()



@router.message(F.text, F.chat.type == "private", ~F.text.startswith("/"))
async def private_message_handler(message: Message, bot: Bot):
    """
    Универсальный хендлер для личных сообщений (не-команд).
    - Если пользователь в режиме "image" -> перевод, генерация, скачивание и отправка картинки.
    - Если режим "chat" или "angry" -> обычный GPT-чат.
    - Если режим "download" -> обработка YouTube ссылки для скачивания.
    ВАЖНО: этот хендлер не обрабатывает команды (они начинаются с "/") — их ловят отдельные хендлеры.
    """
    uid = message.from_user.id
    text = (message.text or "").strip()

    # Если режим не установлен — ничего не делаем
    mode = active_chats.get(uid)
    if not mode:
        return

    # ------------- IMAGE MODE (личка) -------------
    if mode == "image":
        # ограничение/лимит (как в команде /image)
        if not await check_limit(message):
            return

        if not text:
            await message.answer("❌ Опиши картинку текстом")
            return

        progress_msg = await message.answer("⏳ Подготовка...")

        # переводим на английский, если нужно
        try:
            if not is_english(text):
                translated_prompt = await translate_prompt(text)
                logger.info(f"[image] Оригинал: {text} | Перевод: {translated_prompt}")
            else:
                translated_prompt = text
                logger.info(f"[image] Промт уже на англ.: {translated_prompt}")
        except Exception as e:
            await progress_msg.edit_text(f"❌ Ошибка при переводе: {e}")
            logger.exception("translate_prompt error")
            return

        final_prompt = f"{IMAGE} {translated_prompt}".strip() if IMAGE else translated_prompt

        if len(final_prompt) > MAX_IMAGE_PROMPT:
            await progress_msg.edit_text(
                f"⚠️ Промт слишком длинный ({len(final_prompt)} > {MAX_IMAGE_PROMPT}). Сократите описание."
            )
            return

        await progress_msg.edit_text("Перевод завершён\n🟩⬜⬜⬜")

        try:
            # запрос к провайдеру (тот же, что и в /image)
            img_url = await ask_free_image(final_prompt)
            logger.info(f"[image] ask_free_image -> {img_url!r}")

            if not img_url:
                await progress_msg.edit_text("❌ Провайдер не вернул ссылку на изображение.")
                return

            # провайдер может возвращать текст с ссылкой в скобках — нормализуем
            if not (isinstance(img_url, str) and img_url.startswith("http")):
                match = re.search(r'\((https?://[^\)]+)\)', str(img_url))
                if match:
                    img_url = match.group(1)
                else:
                    await progress_msg.edit_text("❌ Не удалось распознать ссылку на картинку.")
                    logger.warning("[image] cannot parse img_url: %r", img_url)
                    return

            await progress_msg.edit_text("Ссылка на картинку получена\n🟩🟩⬜⬜")

            # скачиваем картинку с таймаутом
            timeout = aiohttp.ClientTimeout(total=25)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(img_url) as resp:
                    if resp.status != 200:
                        await progress_msg.edit_text(f"❌ Ошибка скачивания (статус {resp.status})")
                        logger.warning("[image] download failed %s status=%s", img_url, resp.status)
                        return

                    img_bytes = await resp.read()
                    if not img_bytes or len(img_bytes) < 100:
                        await progress_msg.edit_text("❌ Картинка не загрузилась (пустой или слишком маленький ответ).")
                        logger.warning("[image] small image content len=%s", len(img_bytes) if img_bytes else 0)
                        return

            # отправляем
            image_file = BufferedInputFile(img_bytes, filename="generated.png")
            await bot.send_photo(message.chat.id, image_file, caption="✅ Вот твоя картинка")
            await progress_msg.edit_text("Готово\n🟩🟩🟩🟩")


        except asyncio.TimeoutError:
            await progress_msg.edit_text("⏳ Провайдер не ответил вовремя. Попробуй ещё раз.")
            logger.exception("Timeout in image generation")
        except Exception as e:
            await progress_msg.edit_text(f"❌ Ошибка при генерации изображения: {e}")
            logger.exception("Ошибка в ask_free_image / download")

        return  # не проваливаться дальше

    # --- IMAGE_SPECIAL MODE ---
    if mode == "image_special":
        if not await check_limit(message):
            return
        if not text:
            await message.answer("❌ Опиши картинку текстом")
            return

        progress_msg = await message.answer("⏳ Подготовка...")

        # перевод
        if not is_english(text):
            translated_prompt = await translate_prompt(text)
        else:
            translated_prompt = text

        await progress_msg.edit_text("Перевод завершён\n🟩⬜⬜⬜")

        try:
            img_url = await ask_free_pollinations(translated_prompt)
            if not img_url or not img_url.startswith("http"):
                await progress_msg.edit_text("❌ Не удалось получить ссылку на картинку")
                return

            await progress_msg.edit_text("Ссылка на картинку получена\n🟩🟩⬜⬜")

            timeout = aiohttp.ClientTimeout(total=20)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(img_url) as resp:
                    if resp.status == 200:
                        img_bytes = await resp.read()
                        if len(img_bytes) < 100:
                            await progress_msg.edit_text("❌ Картинка не загрузилась")
                            return

                        image_file = BufferedInputFile(img_bytes, filename="generated.png")
                        await bot.send_photo(
                            message.chat.id,
                            image_file,
                            caption="✅ Вот твоя special-картинка"
                        )
                        await progress_msg.edit_text("Готово\n🟩🟩🟩🟩")
                    else:
                        await progress_msg.edit_text(f"❌ Ошибка скачивания (статус {resp.status})")

        except Exception as e:
            await progress_msg.edit_text(f"❌ Ошибка при генерации: {e}")

    # ------------- CHAT / ANGRY -------------
    if mode in ("chat", "angry"):
        # работа с историей
        messages = get_private_history(uid, mode)

        # если system-первая строка несовместима — сбрасываем историю
        if messages and messages[0].get("role") == "system" and messages[0]["content"] != _system_for(mode):
            reset_private_history(uid, mode)
            messages = get_private_history(uid, mode)

        add_private_message(uid, mode, "user", text)

        thinking_msg = await message.answer("⏳ Думаю..." if mode == "chat" else "😡 Думаю по-злому...")

        try:
            # Streaming ответ
            full_reply = ""
            current_message = thinking_msg
            current_text = ""
            last_update = asyncio.get_event_loop().time()
            
            async for chunk in ask_free_gpt_stream(get_private_history(uid, mode)):
                full_reply += chunk
                current_text += chunk
                now = asyncio.get_event_loop().time()
                
                # Обновляем каждую секунду
                if now - last_update > 1.0:
                    safe_text = balance_tags(md_to_telegram_html(current_text))
                    
                    # Если текст переполнит сообщение (>4096), создаём новое
                    if len(safe_text) > 4000:
                        # Отправляем новое сообщение со старым текстом
                        parts = split_for_telegram(safe_text)
                        try:
                            await current_message.edit_text(balance_tags(parts[0]), parse_mode=ParseMode.HTML)
                        except Exception as e:
                            logger.warning(f"Ошибка редактирования HTML: {e}, отправляю без форматирования")
                            await current_message.edit_text(strip_html(safe_truncate(parts[0])))
                        
                        if len(parts) > 1:
                            for part in parts[1:]:
                                try:
                                    current_message = await message.answer(balance_tags(part), parse_mode=ParseMode.HTML)
                                except Exception as e:
                                    logger.warning(f"Ошибка отправки HTML: {e}, отправляю без форматирования")
                                    current_message = await message.answer(strip_html(safe_truncate(part)))
                        
                        # Начинаем новый текст
                        current_text = ""
                        current_message = await message.answer("⏳ Продолжаю...")
                    else:
                        # Обновляем текущее сообщение
                        try:
                            await current_message.edit_text(safe_text, parse_mode=ParseMode.HTML)
                        except Exception as e:
                            logger.warning(f"Ошибка редактирования: {e}, отправляю без форматирования")
                            try:
                                await current_message.edit_text(strip_html(safe_truncate(safe_text)))
                            except Exception:
                                current_message = await message.answer(strip_html(safe_truncate(safe_text)))
                    
                    last_update = now
            
            # Финальное обновление
            add_private_message(uid, mode, "assistant", full_reply)
            
            if current_text:
                safe_text = balance_tags(md_to_telegram_html(current_text))
                parts = split_for_telegram(safe_text)
                try:
                    await current_message.edit_text(balance_tags(parts[0]), parse_mode=ParseMode.HTML)
                except Exception as e:
                    logger.warning(f"Ошибка финального редактирования: {e}")
                    try:
                        await current_message.edit_text(strip_html(safe_truncate(parts[0])))
                    except Exception:
                        current_message = await message.answer(strip_html(safe_truncate(parts[0])))
                
                for part in parts[1:]:
                    try:
                        await message.answer(balance_tags(part), parse_mode=ParseMode.HTML)
                    except Exception as e:
                        logger.warning(f"Ошибка финальной отправки: {e}")
                        await message.answer(strip_html(safe_truncate(part)))
            
        except Exception as e:
            await thinking_msg.edit_text(f"⚠️ Ошибка: {e}")
            logger.exception("ask_free_gpt_stream error")
            return

        return

    # если режим неизвестный — ничего не делаем
    return




@router.message(Command("image_special"), F.chat.type == "private")
async def cmd_image_special(message: Message):
    uid = message.from_user.id
    active_chats[uid] = "image_special"
    reset_private_history(uid, "image_special")
    await message.answer("🎨 Режим special-изображений активирован. Напиши описание картинки.")



@router.message(Command("chat"), F.chat.type == "private")
async def cmd_chat(message: Message):
    uid = message.from_user.id
    active_chats[uid] = "chat"
    reset_private_history(uid, "chat")   # этого достаточно
    await message.answer("💬 Готов! Напиши вопрос.")

@router.message(F.text.in_(["Начать чат ✏️"]), F.chat.type == "private")
async def button_chat(message: Message):
    uid = message.from_user.id
    active_chats[uid] = "chat"
    reset_private_history(uid, "chat")
    await message.answer("💬 Готов! Напиши вопрос.")
@router.message(Command("donate"))

async def cmd_donate(message: Message):
    text = (
        "<b>Если хотите поддержать проект 👾</b>\n\n"
        
        f"USDT (TRC20):<code>{USDT}</code>\n\n"
        f"TON:<code>{TON}</code>\n\n"
        
        "Все собранные средства пойдут на: "
        "<b>Аренду и оплату Базы Данных</b>\n"
    )
    await message.answer(text, parse_mode=ParseMode.HTML)



@router.message(Command("image"))
async def cmd_image(message: Message, bot: Bot):
    if not await check_limit(message):
        return

    uid = message.chat.id
    active_chats[uid] = "image"
    reset_private_history(uid, "image")  # 💡 теперь всегда чистая история

    user_text = message.text.replace("/image", "", 1).strip()
    if not user_text and message.reply_to_message:
        user_text = message.reply_to_message.text.strip()

    if not user_text:
        warn = await message.answer("🎨 Использование: /image описание картинки")
        await asyncio.sleep(60)
        try:
            await message.delete()
            await warn.delete()
        except:
            pass
        return

    progress_msg = await message.answer("⏳ Подготовка...")

    # перевод на английский
    if not is_english(user_text):
        translated_prompt = await translate_prompt(user_text)
        logger.info(f"Оригинал: {user_text} | Перевод: {translated_prompt}")
    else:
        translated_prompt = user_text
        logger.info(f"Промт сразу на англ.: {translated_prompt}")

    await progress_msg.edit_text("Перевод завершён\n🟩⬜⬜⬜")

    try:
        img_url = await ask_free_image(translated_prompt)
        logger.info(f"Получен ответ от ask_free_image: {img_url}")

        if img_url.startswith("❌"):
            await progress_msg.edit_text(img_url)
            return

        if not img_url.startswith("http"):
            match = re.search(r'\((https?://[^\)]+)\)', img_url)
            if match:
                img_url = match.group(1)
            else:
                await progress_msg.edit_text("❌ Не удалось распознать ссылку на картинку")
                return

        await progress_msg.edit_text("Ссылка на картинку получена\n🟩🟩⬜⬜")

        timeout = aiohttp.ClientTimeout(total=20)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(img_url) as resp:
                if resp.status == 200:
                    img_bytes = await resp.read()
                    if len(img_bytes) < 100:
                        await progress_msg.edit_text("❌ Картинка не загрузилась (пустой ответ)")
                        return

                    await progress_msg.edit_text("Картинка скачана\n🟩🟩🟩⬜")
                    image_file = BufferedInputFile(img_bytes, filename="generated.png")

                    await bot.send_photo(
                        message.chat.id,
                        image_file,
                        caption="✅ Вот твоя картинка"
                    )

                    await progress_msg.edit_text("Готово\n🟩🟩🟩🟩")
                else:
                    await progress_msg.edit_text(f"❌ Ошибка скачивания (статус {resp.status})")

    except Exception as e:
        await progress_msg.edit_text(f"❌ Ошибка при генерации изображения: {e}")
        logger.exception("Ошибка в ask_free_image")


@router.message(Command("help"))
async def cmd_help(message: Message):
    await button_handler(Message.model_copy(message, update={"text": "Инструкция 📋"}))


@router.message(Command("about"))
async def cmd_about(message: Message):
    await button_handler(Message.model_copy(message, update={"text": "О боте 🔰"}))



@router.message(Command("angry"))
async def cmd_angry(message: Message, bot: Bot):
    uid = message.from_user.id if message.chat.type == "private" else message.chat.id
    active_chats[uid] = "angry"

    user_text = message.text.replace("/angry", "", 1).strip()
    from middlewares.rate_limit import check_limit

    if not check_limit(message.from_user.id, "angry", 10):
        return await message.reply("⏳ Подождите немного перед следующим /angry")
    if not user_text:
        warn = await message.answer("😡 Использование: /angry твой вопрос")
        await asyncio.sleep(60)
        with contextlib.suppress(Exception):
            await message.delete()
            await warn.delete()
        return

    messages = get_private_history(uid, "angry")
    messages.append({"role": "user", "content": user_text})

    thinking_msg = await message.answer("😡 Думаю по-злому...")

    try:
        # Streaming ответ для /angry
        full_reply = ""
        current_message = thinking_msg
        current_text = ""
        last_update = asyncio.get_event_loop().time()
        
        async for chunk in ask_free_gpt_stream(messages):
            full_reply += chunk
            current_text += chunk
            now = asyncio.get_event_loop().time()
            
            # Обновляем каждую секунду
            if now - last_update > 1.0:
                safe_text = balance_tags(md_to_telegram_html(current_text))
                
                # Если текст переполнит сообщение (>4096), создаём новое
                if len(safe_text) > 4000:
                    # Отправляем новое сообщение со старым текстом
                    parts = split_for_telegram(safe_text)
                    try:
                        await current_message.edit_text(balance_tags(parts[0]), parse_mode=ParseMode.HTML)
                    except Exception as e:
                        logger.warning(f"Ошибка редактирования HTML: {e}")
                        await current_message.edit_text(strip_html(safe_truncate(parts[0])))
                    
                    if len(parts) > 1:
                        for part in parts[1:]:
                            try:
                                current_message = await message.answer(balance_tags(part), parse_mode=ParseMode.HTML)
                            except Exception as e:
                                logger.warning(f"Ошибка отправки HTML: {e}")
                                current_message = await message.answer(strip_html(safe_truncate(part)))
                    
                    # Начинаем новый текст
                    current_text = ""
                    current_message = await message.answer("⏳ Продолжаю...")
                else:
                    # Обновляем текущее сообщение
                    try:
                        await current_message.edit_text(safe_text, parse_mode=ParseMode.HTML)
                    except Exception as e:
                        logger.warning(f"Ошибка редактирования: {e}")
                        try:
                            await current_message.edit_text(strip_html(safe_truncate(safe_text)))
                        except Exception:
                            current_message = await message.answer(strip_html(safe_truncate(safe_text)))
                
                last_update = now
        
        # Финальное обновление
        messages.append({"role": "assistant", "content": full_reply})
        
        if current_text:
            safe_text = balance_tags(md_to_telegram_html(current_text))
            parts = split_for_telegram(safe_text)
            try:
                await current_message.edit_text(balance_tags(parts[0]), parse_mode=ParseMode.HTML)
            except Exception as e:
                logger.warning(f"Ошибка финального редактирования: {e}")
                try:
                    await current_message.edit_text(strip_html(safe_truncate(parts[0])))
                except Exception:
                    current_message = await message.answer(strip_html(safe_truncate(parts[0])))
            
            for part in parts[1:]:
                try:
                    await message.answer(balance_tags(part), parse_mode=ParseMode.HTML)
                except Exception as e:
                    logger.warning(f"Ошибка финальной отправки: {e}")
                    await message.answer(strip_html(safe_truncate(part)))
    
    except Exception as e:
        await thinking_msg.edit_text(f"⚠️ Ошибка: {e}")
        logger.exception("ask_free_gpt_stream error in /angry")


