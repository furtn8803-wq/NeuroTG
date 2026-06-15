import contextlib
import time
import asyncio
from collections import defaultdict
from aiogram.types import Message

# Храним счетчики по чатам
_CHAT_LIMITS = defaultdict(lambda: {"count": 0, "reset": 0})

MAX_QUESTIONS = 15    # сколько сообщений можно за период
RESET_SECONDS = 15*5   # период восстановления


async def check_limit(message: Message) -> bool:
    """
    True = лимит НЕ превышен (можно продолжать).
    False = лимит превышен (остановить обработку).
    """

    # В личке лимитов нет
    if message.chat.type == "private":
        return True

    cid = message.chat.id
    now = time.time()
    info = _CHAT_LIMITS[cid]

    # Сбрасываем счетчик, если окно прошло
    if now > info["reset"]:
        info["count"] = 0
        info["reset"] = now + RESET_SECONDS

    # Проверяем превышение
    if info["count"] >= MAX_QUESTIONS:
        remaining = int((info["reset"] - now) // 60) + 1
        warn = await message.answer(
            f"⚠️ Лимит исчерпан. Попробуй снова через {remaining} мин."
        )

        # Автоматическое удаление
        await asyncio.sleep(60)
        with contextlib.suppress(Exception):
            await message.delete()
            await warn.delete()
        return False

    # Увеличиваем счетчик
    info["count"] += 1
    return True