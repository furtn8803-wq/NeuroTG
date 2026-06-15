import asyncio
import contextlib
import os
import time
from aiogram.utils.markdown import hlink
from aiogram.types import message

from channel import channel_url_from_username
from keyboards.inline import make_welcome_inline, make_back_inline
from utils.memory import PRIVATE_HISTORY, CHAT_LOG
from config import ANGRY, DEF, PHOTO_PATH, ADMIN_ID, CHANNEL_USERNAME, bot
from texts.welcome import WELCOME_TEXT
import broadcast
from typing import List
from aiogram import Bot, Dispatcher, F, Router
from aiogram.types import (
    BotCommandScopeDefault,
    BotCommandScopeAllGroupChats,
    Message,
    BufferedInputFile,
    CallbackQuery,
    BotCommand, FSInputFile,
)
import html
from aiogram.enums import ChatMemberStatus, ParseMode
from dotenv import load_dotenv
from langdetect import detect
from database import Database
import logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
load_dotenv()

# --- Globals -----------------------------------------------------------------
router = Router()
db = Database()
active_chats = {}




def _chars_without_system(msgs):
    return sum(len(m["content"]) for m in msgs if m.get("role") != "system")


def _display_name(u) -> str:
    name = u.full_name or u.username or str(u.id)
    return html.escape(name)

def _get_mode(chat_id: int) -> str:
    # режим для чата по умолчанию — обычный
    return active_chats.get(chat_id, "chat")

def _ensure_system_prompt(messages: list, mode: str) -> list:
    """Гарантируем, что первый элемент истории — правильный system-промпт
       для текущего режима (chat/angry). Если другой — заменяем."""
    prompt = ANGRY if mode == "angry" else DEF
    if not messages:
        return [{"role": "system", "content": prompt}]
    if messages[0].get("role") != "system":
        return [{"role": "system", "content": prompt}] + messages
    # есть system — но он мог быть другим режимом
    if messages[0].get("content") != prompt:
        messages[0]["content"] = prompt
    return messages


async def schedule_delete(bot: Bot, chat_id: int, user_message_id: int, bot_message_id: int, delay: int = 60):
    """Удаляет сообщение пользователя и ответ бота через delay секунд (по умолчанию 60)."""
    await asyncio.sleep(delay)
    for mid in (user_message_id, bot_message_id):
        try:
            await bot.delete_message(chat_id, mid)
        except Exception:
            pass

def get_chat_slice(chat_id: int, minutes: int = 60, max_items: int = 200):
    since = int(time.time()) - minutes * 60
    items = [r for r in reversed(CHAT_LOG[chat_id]) if r["ts"] >= since]
    items = list(reversed(items))
    if len(items) > max_items:
        items = items[-max_items:]
    return items

from aiogram.filters import Command



messages_to_delete = []

async def cleanup_loop():
    """Бесконечный цикл удаления сообщений с обработкой ошибок"""
    while True:
        try:
            for chat_id, msg_id in messages_to_delete:
                with contextlib.suppress(Exception):
                    await bot.delete_message(chat_id, msg_id)
            messages_to_delete.clear()
        except Exception as e:
            logger.error(f"Ошибка в cleanup_loop: {e}")
        
        await asyncio.sleep(60)

# --- Commands & UI ------------------------------------------------------------
BUTTON_TO_COMMAND = {
    "Начать чат ✏️": "/chat",
    "Генерация картинок 🎨": "/image",
    "Инструкция 📋": "/help",
    "О боте 🔰": "/about",
    "Авторассылка 📢": "/broadcast",
}

BOT_COMMANDS: List[BotCommand] = [
    BotCommand(command="start", description="Перезапустить бота"),
    BotCommand(command="chat", description="Начать чат с ИИ"),
    BotCommand(command="angry", description="Злой режим"),
    BotCommand(command="image", description="Генерация изображений"),
    BotCommand(command="image_special", description="Генерация изображений 🤨"),
    BotCommand(command="ask", description="Задать вопрос ИИ (в группах)"),
    BotCommand(command="donate", description="Помощь проекту"),
    BotCommand(command="help", description="Помощь и инструкция"),
    BotCommand(command="about", description="О боте")
]


def is_english(text: str) -> bool:
    try:
        return detect(text) == "en"
    except Exception:
        return False

def get_mode_from_reply(message: Message, bot_id: int) -> str | None:
    if message.reply_to_message and message.reply_to_message.from_user.id == bot_id:
        uid = message.chat.id
        return active_chats.get(uid)
    return None


async def set_commands_menu(bot: Bot) -> None:
    try:
        await bot.set_my_commands(BOT_COMMANDS, scope=BotCommandScopeDefault())       # ЛС
        await bot.set_my_commands(BOT_COMMANDS, scope=BotCommandScopeAllGroupChats()) # Группы
    except Exception as e:
        logger.warning(f"Не удалось установить меню команд: {e}")


# --- Handlers ----------------------------------------------------------------

import os
from aiogram.types import FSInputFile

async def send_welcome_with_photo(message, bot) -> None:
    try:
        if os.path.exists(PHOTO_PATH):
            photo = FSInputFile(PHOTO_PATH)
            await message.answer_photo(
                photo,
                caption=WELCOME_TEXT,
                reply_markup=make_welcome_inline(),
                parse_mode="MarkdownV2",
            )
        else:
            logger.warning(f"Фото не найдено по пути: {PHOTO_PATH}")
            return  # Просто выходим, не отправляем ничего

    except Exception:
        logger.exception("Ошибка отправки приветствия")

# кнопки
@router.message(F.text.in_(set(BUTTON_TO_COMMAND.keys())))
async def button_handler(message: Message):
    uid = message.from_user.id
    text = message.text

    if text == "Начать чат ✏️":
        active_chats[uid] = "chat"
        await message.answer("💬 Готов! Напиши вопрос.")


    elif text == "Генерация картинок 🎨":
        active_chats[uid] = "image"
        await message.answer("🎨 Введи описание картинки.")

    elif text == "Инструкция 📋":
        active_chats[uid] = None
        await message.answer(
    "<b>📖 Инструкция по использованию</b>\n\n"

    "🗨 <b>Чат с нейросетью в ЛС</b>\n"
    "Напиши /chat и любой ВОПРОС или СООБЩЕНИЕ — я отвечу в стиле умного собеседника.\n\n"
    
    "😡 <b>Режим Angry</b>\n"
    "Хочешь жёстких и саркастичных ответов? Введи команду /angry и любой ВОПРОС или СООБЩЕНИЕ.\n\n"

    "🖼 <b>Генерация изображений</b>\n"
    "Напиши /image или /image_special и описание картинки — я превращу его в изображение.\n\n"

    "🧠 <b>Контекст и память</b>\n"
    "Я запоминаю твои предыдущие сообщения в диалоге, чтобы отвечать точнее.\n"
    "Хотите начать с чистого листа? Введи /chat или /angry заного.\n\n"

    "🔗 <b>Добавление в группы</b>\n"
    "Можно использовать бота в группах: просто сделай его администратором и пиши команду /ask или /angry и ВОПРОС.\n"
    "Дополнительных прав не требуется.\n\n"

    "⚙️ <b>Особенности</b>\n"
    "– Если что-то пошло не так — введи /start.\n\n"

    "📬 <b>Связь с разработчиком</b>: @Wit_cherr",
    parse_mode=ParseMode.HTML)


    elif text == "О боте 🔰":
        active_chats[uid] = None
        await message.answer(
            "🤖 <b>О боте:</b>\n"
            "• Написан на: Python\n"
            "• Версия: 1.1.2\n"
            "• Полностью бесплатный\n\n"
            "✅ Это официальный бот. У него нет копий или подделок, кроме наших <b>официальных интеграций</b>, "
            "которые мы подключаем для удобства пользователей.\n\n"
            "📌 История версий:\n"
            "• v1.0.0 — Released on July 28, 2025\n"
            "• v1.1.0 — Released on August 28, 2025\n\n"
            "<a href='https://telegra.ph/Polzovatelskoe-soglashenie-NeuroTGram-bot-08-26'>Пользовательское соглашение</a>\n",

            parse_mode=ParseMode.HTML

        )


    elif text == "Авторассылка 📢":
            if message.from_user.id != ADMIN_ID:
                return await message.answer("❌ Нет прав.")
            await message.answer("✉️ Введите сообщение для рассылки:")



from aiogram.enums import ParseMode



