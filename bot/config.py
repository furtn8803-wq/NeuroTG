# bot/config.py
import os
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.strategy import FSMStrategy
from aiogram.fsm.storage.memory import MemoryStorage  # ✅ добавлено
from dotenv import load_dotenv

# === Загружаем .env ===
load_dotenv()

# === Пути и окружение ===
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(BASE_DIR)

# === ВАЛИДАЦИЯ обязательных переменных ===
BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise ValueError("❌ BOT_TOKEN не установлен в .env файле! Добавь переменную окружения BOT_TOKEN=<твой_токен>")

ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or 0)
CHANNEL_USERNAME = os.getenv("CHANNEL_USERNAME")       # например "@mychannel"
PHOTO_PATH = os.path.join(BASE_DIR, "photo", "photo1.jpg")

# --- ПАРАМЕТРЫ ИЗ ОКРУЖЕНИЯ ---
ANGRY = os.getenv("ANGRY")
DEF = os.getenv("DEFAULT")
IMAGE = os.getenv("IMAGE")
MAX_IMAGE_PROMPT = int(os.getenv("MAX_PROMPT", "1200"))  # ограничение длины промта

if not ANGRY or not DEF:
    raise ValueError("❌ ANGRY и DEFAULT промпты не установлены в .env файле!")

# === Инициализация бота и диспетчера ===
bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)

# 🧠 ВАЖНО: Добавляем хранилище FSM, иначе состояния (например DownloadState) не сохраняются
storage = MemoryStorage()

dp = Dispatcher(storage=storage, fsm_strategy=FSMStrategy.CHAT)