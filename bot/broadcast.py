import asyncio
import logging
import os
from aiogram import Router, Bot, F
from aiogram.types import Message, CallbackQuery, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.filters import Command
from aiogram.enums import ParseMode

from keyboards.keyboard import get_main_keyboard
from database import Database
from stats_service import BroadcastService

from states import BroadcastStates

ADMIN_ID = os.getenv("ADMIN_ID")

from dotenv import load_dotenv
load_dotenv()
logger = logging.getLogger(__name__)
router = Router()
db = Database('database.db')  # Исправляю: добавляю путь к БД

# Таймаут для рассылки (10 сек на одно сообщение)
BROADCAST_TIMEOUT = 10


@router.message(Command("broadcast"))
async def cmd_broadcast(message: Message, state: FSMContext):
    if message.from_user.id != int(ADMIN_ID or 0):
        return await message.answer("❌ Нет прав.")
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 Всем пользователям", callback_data="bc_all")],
        [InlineKeyboardButton(text="🔥 Только активным 24ч", callback_data="bc_active_24h")],
        [InlineKeyboardButton(text="📅 Активным за неделю", callback_data="bc_active_7d")],
    ])
    
    await message.answer("✉️ Введите сообщение для рассылки (текст/фото/документ):")
    await state.set_state(BroadcastStates.waiting_for_content)


@router.message(BroadcastStates.waiting_for_content)
async def broadcast_content_handler(message: Message, state: FSMContext):
    """Сохраняем контент и показываем выбор категории"""
    await state.update_data(broadcast_content=message)
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 Всем пользователям", callback_data="bc_all")],
        [InlineKeyboardButton(text="🔥 Только активным 24ч", callback_data="bc_active_24h")],
        [InlineKeyboardButton(text="📅 Активным за неделю", callback_data="bc_active_7d")],
    ])
    
    await message.answer("📤 Выберите кому отправить:", reply_markup=kb)


@router.callback_query(lambda c: c.data.startswith("bc_"))
async def broadcast_select_category(callback, state: FSMContext, bot: Bot):
    """Выбор категории получателей с обработкой ошибок"""
    filter_type = callback.data.replace("bc_", "")
    
    try:
        # Получить количество получателей
        if filter_type == "all":
            count = db.get_users_count()
            desc = "всем пользователям"
        elif filter_type == "active_24h":
            count = db.get_users_active_today()
            desc = "активным за 24 часа"
        elif filter_type == "active_7d":
            count = db.get_users_active_week()
            desc = "активным за неделю"
        else:
            count = 0
            desc = "неизвестно"
        
        await callback.message.edit_text(
            f"⏳ Отправляю сообщение {desc}...\n"
            f"Всего получателей: <b>{count}</b>\n\n"
            f"Пожалуйста, ждите...",
            parse_mode="HTML"
        )
        await callback.answer()
        
        # Сохраняем тип фильтра и начинаем рассылку
        data = await state.get_data()
        broadcast_message = data.get("broadcast_content")
        
        if not broadcast_message:
            await callback.message.edit_text("❌ Ошибка: сообщение не найдено")
            return
        
        # Запускаем рассылку с таймаутом
        try:
            report = await asyncio.wait_for(
                BroadcastService.send_broadcast(
                    bot,
                    broadcast_message,
                    filter_type=filter_type
                ),
                timeout=300  # 5 минут максимум на всю рассылку
            )
        except asyncio.TimeoutError:
            logger.error("Рассылка превысила таймаут (300 сек)")
            await callback.message.edit_text(
                "⏱️ <b>Ошибка:</b> Рассылка заняла слишком много времени. Попробуйте позже.",
                parse_mode="HTML"
            )
            await state.clear()
            return
        
        # Форматируем и отправляем отчёт
        if hasattr(BroadcastService, 'format_broadcast_report'):
            report_text = BroadcastService.format_broadcast_report(report)
        else:
            # Fallback если формата нет
            report_text = (
                f"<b>📊 Отчёт рассылки:</b>\n"
                f"Отправлено: <b>{report.get('success', 0)}</b>\n"
                f"Ошибок: <b>{report.get('failed', 0)}</b>\n"
                f"Успешность: <b>{report.get('success_rate', 0):.1f}%</b>"
            )
        
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="👥 Топ пользователи", callback_data="show_top_users")],
            [InlineKeyboardButton(text="😴 Неактивные", callback_data="show_inactive_users")],
            [InlineKeyboardButton(text="💬 Группы", callback_data="show_chats")],
            [InlineKeyboardButton(text="◀️ Назад к статистике", callback_data="back_to_stats")],
        ])
        
        await callback.message.edit_text(report_text, parse_mode="HTML", reply_markup=kb)
        await state.clear()
        
    except Exception as e:
        logger.error(f"Ошибка в broadcast_select_category: {e}")
        await callback.message.edit_text(
            f"❌ <b>Ошибка при рассылке:</b>\n{str(e)[:100]}",
            parse_mode="HTML"
        )
        await state.clear()


# Старый обработчик для совместимости
@router.message(BroadcastStates.waiting_for_confirmation)
async def broadcast_confirm_handler_legacy(message: Message, state: FSMContext):
    """Совместимость со старым кодом"""
    await state.clear()
    await message.answer("✅ Старый формат рассылки - используйте /broadcast вместо этого.", 
                        reply_markup=get_main_keyboard(message.from_user.id))


@router.callback_query(F.data == "back_to_stats")
async def broadcast_back_to_stats(callback: CallbackQuery):
    """Возврат к полной статистике"""
    from stats_service import StatsService
    
    text = StatsService.format_stats_report()
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 Топ пользователи", callback_data="show_top_users")],
        [InlineKeyboardButton(text="😴 Неактивные", callback_data="show_inactive_users")],
        [InlineKeyboardButton(text="💬 Группы", callback_data="show_chats")],
    ])
    
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    await callback.answer()