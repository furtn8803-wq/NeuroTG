
import logging
import time
from typing import Any, Dict, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import Message, CallbackQuery
from config import bot  # твой aiogram.Bot

class LoggerMiddleware(BaseMiddleware):
    """
    Логирование сообщений и callback:
      - Приватные чаты
      - Разрешённые команды в группах, адресованные боту
      - CallbackQuery
    Также сохраняет чаты и пользователей.
    """

    def __init__(self, db, logger: logging.Logger, allowed_commands=None):
        super().__init__()
        self.db = db
        self.logger = logger
        self._bot_username: str | None = None
        self.allowed_commands = set(allowed_commands or {"ask", "angry"})

    async def _ensure_bot_username(self):
        """Кэшируем username бота"""
        if not self._bot_username:
            try:
                me = await bot.get_me()
                if me and me.username:
                    self._bot_username = me.username.lower().lstrip("@")
            except Exception:
                self._bot_username = None

    async def __call__(
        self,
        handler: Callable[[Any, Dict[str, Any]], Awaitable[Any]],
        event: Any,
        data: Dict[str, Any],
    ):
        try:
            # ===================== MESSAGE =====================
            if isinstance(event, Message):
                chat = event.chat
                user = event.from_user
                text = (event.text or event.caption or "").strip() if (event.text or event.caption) else None
                should_log = False

                if chat and user:
                    # --- Приватные чаты — всегда логируем ---
                    if chat.type == "private":
                        should_log = True

                    # --- В группах логируем только разрешённые команды ---
                    elif event.entities:
                        for ent in event.entities:
                            if ent.type == "bot_command":
                                cmd_full = event.text[ent.offset: ent.offset + ent.length] if event.text else ""
                                clean_cmd = cmd_full.lstrip("/").split("@", 1)[0].lower()

                                if clean_cmd in self.allowed_commands:
                                    # Команда с @username
                                    if "@" in cmd_full:
                                        await self._ensure_bot_username()
                                        target = cmd_full.split("@", 1)[1].lower().lstrip("@")
                                        if self._bot_username and target == self._bot_username:
                                            should_log = True
                                    else:
                                        # Команда без @ — считаем, что бот
                                        should_log = True

                    if should_log:
                        self._log_user_and_chat(user, chat, text)

            # ===================== CALLBACK =====================
            elif isinstance(event, CallbackQuery):
                user = event.from_user
                chat = event.message.chat if event.message else None
                if user and chat:
                    payload = f"callback:{event.data}" if event.data else "callback"
                    self._log_user_and_chat(user, chat, payload)

        except Exception as e:
            try:
                self.logger.exception(f"LoggerMiddleware error: {e}")
            except Exception:
                pass

        return await handler(event, data)

    # ===================== HELPERS =====================
    def _log_user_and_chat(self, user, chat, text: str | None):
        """
        Сохраняем чат, пользователя и сообщение в БД.
        touch_chat и touch_user — безопасные, если их нет, просто логируем сообщение.
        """
        try:
            # --- Чат ---
            if hasattr(self.db, "touch_chat"):
                self.db.touch_chat(
                    chat_id=chat.id,
                    title=getattr(chat, "title", "") or "",
                    type=chat.type
                )

            # --- Пользователь ---
            if hasattr(self.db, "touch_user"):
                self.db.touch_user(user)  # исправлено

            # --- Сообщение ---
            if hasattr(self.db, "log_message"):
                self.db.log_message(
                    chat_id=chat.id,
                    user_id=user.id,
                    username=user.username or getattr(user, "full_name", "") or "",
                    text=text or "<non-text-message>",
                    ts=int(time.time())
                )
        except Exception as e:
            self.logger.error(f"DB logging error: {e}")