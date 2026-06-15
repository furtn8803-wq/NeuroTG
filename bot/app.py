import asyncio
import logging
import os
import sys
import sqlite3
import threading
from datetime import datetime

from config import dp, bot, CHANNEL_USERNAME
from database import Database
from middlewares.logger import LoggerMiddleware
from handlers import  cleanup_loop
from routers import private, groups, admin

from aiogram import Dispatcher
from dotenv import load_dotenv
from apscheduler.schedulers.asyncio import AsyncIOScheduler
import pytz

from routers.private import SubscriptionMiddleware

# === Настройки ===
DB_PATH = "database.db"   # твоя SQLite база
db_lock = threading.Lock()  # общий замок для синхронизации доступа

# === Работа с базой ===
def clear_database():
    """Очищает все таблицы в базе"""
    with db_lock:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()

        cur.execute("PRAGMA foreign_keys = OFF;")
        cur.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = cur.fetchall()

        for table in tables:
            cur.execute(f"DELETE FROM {table[0]};")

        conn.commit()
        conn.close()

        print(f"[{datetime.now()}] ✅ База данных очищена")

# === Планировщик ===
def start_scheduler():
    scheduler = AsyncIOScheduler(timezone=pytz.timezone("Europe/Moscow"))
    scheduler.add_job(clear_database, 'cron', hour=0, minute=0)  # каждый день в 00:00
    scheduler.start()
    return scheduler

# === Основная логика бота ===
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("bot")

# инициализация БД
db = Database(DB_PATH)

# подключаем middlewares
dp.message.middleware(LoggerMiddleware(db, logger))
dp.callback_query.middleware(LoggerMiddleware(db, logger))

dp.message.middleware(SubscriptionMiddleware(CHANNEL_USERNAME))
dp.callback_query.middleware(SubscriptionMiddleware(CHANNEL_USERNAME))

def register_routers(dp: Dispatcher):
    dp.include_router(private.router)
    dp.include_router(groups.router)
    dp.include_router(admin.router)


async def _memory_cleanup_task():
    """Фоновая задача для периодической очистки памяти истории каждые 10 минут"""
    while True:
        try:
            await asyncio.sleep(600)  # 10 минут
            from utils.memory import _cleanup_expired_history, PRIVATE_HISTORY, LAST_USED, _history_lock
            with _history_lock:
                _cleanup_expired_history()
            logger.info(f"✅ Очищена память истории: {len(PRIVATE_HISTORY)} активных, {len(LAST_USED)} отслеживаемых")
        except Exception as e:
            logger.error(f"Ошибка в _memory_cleanup_task: {e}")





async def main():
    try:
        from keep_alive import keep_alive
        keep_alive()
    except Exception:
        pass

    register_routers(dp)

    # стартуем планировщик очистки
    start_scheduler()

    # твоя старая задача (если нужна)
    asyncio.create_task(cleanup_loop())
    
    # Фоновая задача для очистки истории памяти каждые 10 минут
    asyncio.create_task(_memory_cleanup_task())

    await dp.start_polling(bot)

if __name__ == "__main__":   # ✅ исправлено
    asyncio.run(main())