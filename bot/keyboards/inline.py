from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from channel import channel_url_from_username
from config import CHANNEL_USERNAME


def make_welcome_inline() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📋 Команды", callback_data="show_commands")]
        ]
    )
def make_back_inline() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Назад", callback_data="back_to_welcome")]
        ]
    )
def make_subscribe_keyboard() -> InlineKeyboardMarkup:
    rows = []
    url = channel_url_from_username(CHANNEL_USERNAME)
    if url:
        rows.append([InlineKeyboardButton(text="📢 Перейти в канал", url=url)])
    rows.append([InlineKeyboardButton(text="✅ Проверить подписку", callback_data="check_sub")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
def stats_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 Список за 24ч", callback_data="show_users_24h")]
    ])

from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

def stats_main_keyboard(groups_count: int, users_count: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"Все чаты ({groups_count})", callback_data="show_chats")],
        [InlineKeyboardButton(text=f"Все пользователи ({users_count})", callback_data="show_users")],
    ])

def back_to_stats_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back_to_stats")]
    ])