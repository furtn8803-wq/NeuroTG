import asyncio
import contextlib
import time
import logging
from datetime import datetime
from collections import defaultdict

from aiogram import Router, F, Bot
from aiogram.types import Message
from aiogram.enums import ParseMode
from aiogram.filters import Command

from broadcast import db
from handlers import active_chats, _get_mode, logger
from services.gpt import ask_free_gpt, ask_free_gpt_stream
from utils.md_html import balance_tags, split_for_telegram, md_to_telegram_html, safe_truncate, strip_html

log = logging.getLogger("reply-handler")

# Создаём роутер для группового обработчика
router = Router()

# --- простейший лимитер ---
_LIMITS = defaultdict(lambda: {"n": 0, "reset": 0})
MAX_COUNT = 10         # сколько сообщений подряд
WINDOW_SEC = 180      # окно сброса

async def check_limit(message: Message) -> bool:
    key = (message.chat.id, message.from_user.id, "reply")
    now = time.time()
    d = _LIMITS[key]

    if now > d["reset"]:
        d["n"] = 0
        d["reset"] = now + WINDOW_SEC

    if d["n"] >= MAX_COUNT:
        try:
            await message.answer("⚠️ Слишком часто. Попробуй позже.")
        except Exception:
            pass
        return False

    d["n"] += 1
    return True


@router.message(
    F.chat.type.in_(["group", "supergroup"]),
    ~F.reply_to_message,            # ⬅️ не трогаем реплаи
    ~F.text.regexp(r"^/"),          # ⬅️ не трогаем команды
    flags={"run_task": True},
)

@router.message(
    F.chat.type.in_(["group", "supergroup"]) & F.reply_to_message
)
async def reply_to_bot(message: Message, bot: Bot):
    log.info("🔥 reply handler fired: chat_id=%s msg_id=%s", message.chat.id, message.message_id)

    if not message.reply_to_message or not message.reply_to_message.from_user:
        return

    me = await bot.get_me()
    if message.reply_to_message.from_user.id != me.id:
        return

    if message.text and message.text.startswith("/"):
        return

    # ⬇️ проверка лимита
    if not await check_limit(message):
        return

    chat_id = message.chat.id
    mode = _get_mode(chat_id)
    user_text = message.text or message.caption or ""
    if not user_text:
        return

    # Получить ник пользователя
    user_username = message.from_user.username or message.from_user.first_name or f"User{message.from_user.id}"
    
    # Использовать память вместо БД (как в ДМ)
    from utils.memory import get_private_history, add_private_message
    messages = get_private_history(chat_id, mode)
    # Отправляем ник вместе с сообщением
    messages.append({"role": "user", "content": f"({user_username}): {user_text}"})

    thinking = "😡 Думаю по-злому..." if mode == "angry" else "⏳ Думаю..."
    thinking_msg = await message.answer(thinking)

    try:
        # Streaming ответ
        full_reply = ""
        current_message = thinking_msg
        current_text = ""
        last_update = time.time()
        
        async for chunk in ask_free_gpt_stream(messages):
            full_reply += chunk
            current_text += chunk
            now = time.time()
            
            # Обновляем каждую секунду
            if now - last_update > 1.0:
                safe_reply = balance_tags(md_to_telegram_html(current_text))
                
                # Если текст переполнит сообщение (>4096), создаём новое
                if len(safe_reply) > 4000:
                    # Отправляем новое сообщение со старым текстом
                    parts = split_for_telegram(safe_reply)
                    try:
                        await current_message.edit_text(balance_tags(parts[0]), parse_mode=ParseMode.HTML)
                    except Exception as e:
                        log.warning(f"Ошибка редактирования HTML: {e}")
                        await current_message.edit_text(strip_html(safe_truncate(parts[0])))
                    
                    if len(parts) > 1:
                        for part in parts[1:]:
                            try:
                                current_message = await message.answer(balance_tags(part), parse_mode=ParseMode.HTML)
                            except Exception as e:
                                log.warning(f"Ошибка отправки HTML: {e}")
                                current_message = await message.answer(strip_html(safe_truncate(part)))
                    
                    # Начинаем новый текст
                    current_text = ""
                    current_message = await message.answer("⏳ Продолжаю...")
                else:
                    # Обновляем текущее сообщение
                    try:
                        await current_message.edit_text(safe_reply, parse_mode=ParseMode.HTML)
                    except Exception as e:
                        log.warning(f"Ошибка редактирования: {e}")
                        try:
                            await current_message.edit_text(strip_html(safe_truncate(safe_reply)))
                        except Exception:
                            current_message = await message.answer(strip_html(safe_truncate(safe_reply)))
                
                last_update = now
        
        
        # Память уже обновлена (messages - это ссылка на PRIVATE_HISTORY[chat_id])

        if current_text:
            safe_reply = balance_tags(md_to_telegram_html(current_text))
            parts = split_for_telegram(safe_reply)
            try:
                await current_message.edit_text(balance_tags(parts[0]), parse_mode=ParseMode.HTML)
            except Exception as e:
                log.warning(f"Ошибка финального редактирования: {e}")
                try:
                    await current_message.edit_text(strip_html(safe_truncate(parts[0])))
                except Exception:
                    current_message = await message.answer(strip_html(safe_truncate(parts[0])))
            
            for part in parts[1:]:
                try:
                    await message.answer(balance_tags(part), parse_mode=ParseMode.HTML)
                except Exception as e:
                    log.warning(f"Ошибка финальной отправки: {e}")
                    await message.answer(strip_html(safe_truncate(part)))

        log.info("✅ reply sent")
        
    except Exception as e:
        log.exception("LLM fail: %s", e)
        await thinking_msg.edit_text(f"⚠️ Ошибка: {e}")
        return

from broadcast import db

@router.message(Command("ask"), F.chat.type.in_(["group", "supergroup"]))
async def cmd_ask(message: Message, bot: Bot):
    if not await check_limit(message):
        return

    # 🟢 фикс: записываем юзера в БД
    db.log_message(
        chat_id=message.chat.id,
        user_id=message.from_user.id,
        username=message.from_user.username or message.from_user.full_name,
        text=message.text,
        ts=int(time.time())
    )

    chat_id = message.chat.id
    active_chats[chat_id] = "chat"
    user_text = message.text.replace("/ask", "", 1).strip()
    if not user_text:
        warn = await message.answer("💬 Использование: /ask твой вопрос")
        await asyncio.sleep(60)
        with contextlib.suppress(Exception):
            await message.delete(); await warn.delete()
        return

    # Получить ник пользователя
    user_username = message.from_user.username or message.from_user.first_name or f"User{message.from_user.id}"

    # Использовать память вместо БД (как в ДМ)
    from utils.memory import get_private_history
    messages = get_private_history(chat_id, "chat")
    # Отправляем ник вместе с сообщением
    messages.append({"role": "user", "content": f"({user_username}): {user_text}"})

    thinking_msg = await message.answer("⏳ Думаю...")
    
    try:
        # Streaming ответ
        full_reply = ""
        current_message = thinking_msg
        current_text = ""
        last_update = time.time()
        
        async for chunk in ask_free_gpt_stream(messages):
            full_reply += chunk
            current_text += chunk
            now = time.time()
            
            # Обновляем каждую секунду
            if now - last_update > 1.0:
                safe = balance_tags(md_to_telegram_html(current_text))
                
                # Если текст переполнит сообщение (>4096), создаём новое
                if len(safe) > 4000:
                    # Отправляем новое сообщение со старым текстом
                    parts = split_for_telegram(safe)
                    try:
                        await current_message.edit_text(balance_tags(parts[0]), parse_mode=ParseMode.HTML)
                    except Exception as e:
                        log.warning(f"Ошибка редактирования HTML: {e}")
                        await current_message.edit_text(strip_html(safe_truncate(parts[0])))
                    
                    if len(parts) > 1:
                        for part in parts[1:]:
                            try:
                                current_message = await message.answer(balance_tags(part), parse_mode=ParseMode.HTML)
                            except Exception as e:
                                log.warning(f"Ошибка отправки HTML: {e}")
                                current_message = await message.answer(strip_html(safe_truncate(part)))
                    
                    # Начинаем новый текст
                    current_text = ""
                    current_message = await message.answer("⏳ Продолжаю...")
                else:
                    # Обновляем текущее сообщение
                    try:
                        await current_message.edit_text(safe, parse_mode=ParseMode.HTML)
                    except Exception as e:
                        log.warning(f"Ошибка редактирования: {e}")
                        try:
                            await current_message.edit_text(strip_html(safe_truncate(safe)))
                        except Exception:
                            current_message = await message.answer(strip_html(safe_truncate(safe)))
                
                last_update = now
        
       
        # Память уже обновлена (messages - это ссылка на PRIVATE_HISTORY[chat_id])

        if current_text:
            safe = balance_tags(md_to_telegram_html(current_text))
            for i, part in enumerate(split_for_telegram(safe)):
                if i == 0:
                    try:
                        await current_message.edit_text(balance_tags(part), parse_mode=ParseMode.HTML)
                    except Exception as e:
                        log.warning(f"Ошибка финального редактирования: {e}")
                        try:
                            await current_message.edit_text(strip_html(safe_truncate(part)))
                        except Exception:
                            current_message = await message.answer(strip_html(safe_truncate(part)))
                else:
                    try:
                        await message.answer(balance_tags(part), parse_mode=ParseMode.HTML)
                    except Exception as e:
                        log.warning(f"Ошибка финальной отправки: {e}")
                        await message.answer(strip_html(safe_truncate(part)))
    
    except Exception as e:
        log.exception("ask_free_gpt_stream error: %s", e)
        await thinking_msg.edit_text(f"⚠️ Ошибка: {e}")












'''@router.message(Command("history"))
async def cmd_history(message: Message):
    # ✅ доступ только в группах
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer("ℹ️ Доступно только в группах.")

    # забираем недавние сообщения
    items = db.get_recent_messages(message.chat.id, minutes=60, limit=100)
    if not items:
        return await message.answer("🤷 Нет собранной истории за последние 60 минут.")

    # формируем компактные строки
    lines = []
    for uname, text, ts in items:
        t = datetime.fromtimestamp(ts).strftime("%H:%M")
        uname = f"@{uname}" if not uname.startswith("@") else uname
        snippet = (text[:60] + "…") if len(text) > 60 else text
        lines.append(f"{t} | {uname}: {snippet}")

    system_prompt = (
        """Ты помощник для группового чата. Сделай краткую сводку последних сообщений.
В сводке отрази:
1. Главные темы и вопросы.
2. Кто что предлагал или говорил (имена пользователей важны).
3. Итоговые договорённости или нерешённые вопросы.
Пиши кратко, списком, без лишних деталей."""
    )

    user_prompt = "Сделай сводку:\n" + "\n".join(lines)

    # 🔧 ограничиваем размер (чтобы провайдер не падал)
    if len(user_prompt) > 4000:
        user_prompt = user_prompt[:4000] + "… (обрезано)"

    messages_for_gpt = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    # одно сообщение-заготовка
    thinking_msg = await message.answer("🧾 Собираю сводку…")

    # запрос к нейросети
    reply = await ask_free_gpt(messages_for_gpt)

    # балансировка тегов и оформление
    safe_reply = balance_tags(md_to_telegram_html(reply))
    header = f"<b>Сводка за 60 мин. (сообщений: {len(items)})</b>\n\n"
    safe_reply = header + safe_reply

    # делим на части по 4096 символов
    parts = split_for_telegram(safe_reply)
    if parts:
        # первую часть редактируем в уже созданном сообщении
        await thinking_msg.edit_text(balance_tags(parts[0]), parse_mode=ParseMode.HTML)
        # остальные шлём как новые сообщения
        for part in parts[1:]:
            await message.answer(balance_tags(part), parse_mode=ParseMode.HTML)

async def summarize_long_history(lines: list[str], system_prompt: str) -> str:
    MAX_CHUNK = 1500  # количество строк на один кусок
    chunks = [lines[i:i+MAX_CHUNK] for i in range(0, len(lines), MAX_CHUNK)]

    summaries = []
    for i, chunk in enumerate(chunks, start=1):
        user_prompt = "Сделай сводку (часть {}/{}):\n".format(i, len(chunks)) + "\n".join(chunk)
        messages_for_gpt = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        reply = await ask_free_gpt(messages_for_gpt)
        summaries.append(f"Часть {i}/{len(chunks)}:\n{reply}")

    # Теперь объединяем части в одну финальную сводку
    final_prompt = "Объедини эти части в итоговую сводку:\n\n" + "\n\n".join(summaries)
    messages_for_gpt = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": final_prompt},
    ]
    final_reply = await ask_free_gpt(messages_for_gpt)
    return final_reply
'''