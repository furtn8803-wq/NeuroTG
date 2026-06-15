from aiogram import Router
from aiogram.filters import Command
from aiogram import F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from broadcast import db
from keyboards.inline import back_to_stats_keyboard, stats_main_keyboard
from stats_service import StatsService, BroadcastService

from states import BroadcastStates
from datetime import datetime, timedelta
import os, time, asyncio
from aiogram.filters import Command
from aiogram.utils.markdown import hlink
from aiogram.enums import ParseMode
from html import escape
import logging

logger = logging.getLogger(__name__)
router = Router()
from config import ADMIN_ID

@router.message(F.text == "Авторассылка 📢")
async def broadcast_start_handler(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return await message.answer("❌ Нет прав.")
    
    # Сразу переходим на новый формат
    await message.answer("✉️ Введите сообщение для рассылки (текст/фото/документ):")
    await state.set_state(BroadcastStates.waiting_for_content)


@router.message(Command("stats"))
async def cmd_stats(message: Message):
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return

    text = StatsService.format_stats_report()
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 Топ пользователи", callback_data="show_top_users")],
        [InlineKeyboardButton(text="😴 Неактивные", callback_data="show_inactive_users")],
        [InlineKeyboardButton(text="💬 Группы", callback_data="show_chats")],
    ])
    
    await message.answer(text, parse_mode=ParseMode.HTML, reply_markup=kb)

from html import escape

@router.callback_query(F.data == "show_top_users")
async def show_top_users(callback: CallbackQuery):
    text = StatsService.format_user_details(limit=15)
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Назад", callback_data="back_to_stats")],
    ])
    
    await callback.message.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
    await callback.answer()

@router.callback_query(F.data == "show_inactive_users")
async def show_inactive_users(callback: CallbackQuery):
    text = StatsService.format_inactive_users(days=7, limit=15)
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Назад", callback_data="back_to_stats")],
    ])
    
    await callback.message.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
    await callback.answer()

@router.callback_query(F.data == "show_chats")
async def show_chats(callback: CallbackQuery):
    groups = db.get_all_groups()  # chat_id, title, username, type
    lines = []

    for chat_id, title, username, chat_type in groups:
        name = escape(title or f"Chat {chat_id}")  # экранируем HTML
        # делаем ссылку только для открытых групп/супергрупп с username
        url = f"https://t.me/{username}" if username and chat_type in ("group", "supergroup") else None
        if url:
            lines.append(f"• <a href='{url}'>{name}</a>")
        else:
            lines.append(f"• {name} (id={chat_id})")

    text = "<b>💬 Все группы ({total})</b>\n\n".format(total=len(groups)) + ("\n".join(lines) or "—")
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Назад", callback_data="back_to_stats")],
    ])
    
    await callback.message.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
    await callback.answer()

@router.callback_query(F.data == "back_to_stats")
async def back_to_stats(callback: CallbackQuery):
    text = StatsService.format_stats_report()
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 Топ пользователи", callback_data="show_top_users")],
        [InlineKeyboardButton(text="😴 Неактивные", callback_data="show_inactive_users")],
        [InlineKeyboardButton(text="💬 Группы", callback_data="show_chats")],
    ])
    
    await callback.message.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
    await callback.answer()