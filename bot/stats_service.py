"""
Сервис для расширенной статистики и рассылки
"""
import asyncio
import logging
import time
from datetime import datetime, timedelta
from database import Database

logger = logging.getLogger(__name__)
db = Database('database.db')


class StatsService:
    """Сервис для получения подробной статистики"""
    
    @staticmethod
    def get_users_stats() -> dict:
        """Получить полную статистику по пользователям"""
        total = db.get_users_count()
        active_24h = db.get_users_active_today()
        active_7d = db.get_users_active_week()
        inactive_7d = len(db.get_users_inactive_days(7))
        
        return {
            'total': total,
            'active_24h': active_24h,
            'active_7d': active_7d,
            'inactive_7d': inactive_7d,
            'inactive_30d': len(db.get_users_inactive_days(30))
        }

    @staticmethod
    def get_chats_stats() -> dict:
        """Получить полную статистику по группам"""
        groups = db.get_all_groups()
        total = len(groups)
        
        return {
            'total': total,
            'groups': groups
        }

    @staticmethod
    def format_stats_report() -> str:
        """Форматированный отчёт по статистике"""
        users = StatsService.get_users_stats()
        chats = StatsService.get_chats_stats()
        
        text = (
            "<b>📊 Полная Статистика</b>\n\n"
            "<b>👥 Пользователи:</b>\n"
            f"  • Всего: <b>{users['total']}</b>\n"
            f"  • Активны сегодня (24ч): <b>{users['active_24h']}</b> ({users['active_24h']*100//max(users['total'],1)}%)\n"
            f"  • Активны на неделе (7д): <b>{users['active_7d']}</b> ({users['active_7d']*100//max(users['total'],1)}%)\n"
            f"  • Неактивны неделю: <b>{users['inactive_7d']}</b>\n"
            f"  • Неактивны месяц: <b>{users['inactive_30d']}</b>\n\n"
            "<b>💬 Группы/Каналы:</b>\n"
            f"  • Всего: <b>{chats['total']}</b>\n"
        )
        
        return text

    @staticmethod
    def format_user_details(limit: int = 10) -> str:
        """Детали по топ активным пользователям"""
        users = db.get_all_users()[:limit]
        
        lines = ["<b>🔝 Топ активные пользователи:</b>\n"]
        for i, (uid, username, first, last, last_active) in enumerate(users, 1):
            name = f"@{username}" if username else f"{first or ''} {last or ''}".strip() or f"ID{uid}"
            dt = datetime.fromtimestamp(last_active)
            time_ago = _format_time_ago(dt)
            lines.append(f"{i}. {name} (активен {time_ago})")
        
        return "\n".join(lines)

    @staticmethod
    def format_inactive_users(days: int = 7, limit: int = 10) -> str:
        """Неактивные пользователи"""
        users = db.get_users_inactive_days(days)[:limit]
        
        lines = [f"<b>😴 Неактивны {days}+ дней (топ {limit}):</b>\n"]
        for i, (uid, username, first, last, last_active) in enumerate(users, 1):
            name = f"@{username}" if username else f"{first or ''} {last or ''}".strip() or f"ID{uid}"
            dt = datetime.fromtimestamp(last_active)
            time_ago = _format_time_ago(dt)
            lines.append(f"{i}. {name} (последний раз {time_ago} назад)")
        
        return "\n".join(lines)


class BroadcastService:
    """Сервис для безопасной рассылки с отчётом"""
    
    @staticmethod
    async def send_broadcast(bot, message, filter_type: str = "all") -> dict:
        """
        Безопасная рассылка с отчётом
        
        Args:
            bot: Bot instance
            message: Message объект с контентом для рассылки
            filter_type: "all" | "active_24h" | "active_7d"
        
        Returns:
            dict с результатами
        """
        # Получить список пользователей
        if filter_type == "all":
            users = db.get_all_users()
        elif filter_type == "active_24h":
            since = int(time.time()) - 24 * 3600
            users = db.get_active_users_since(since)
        elif filter_type == "active_7d":
            since = int(time.time()) - 7 * 24 * 3600
            users = db.get_active_users_since(since)
        else:
            users = db.get_all_users()
        
        total = len(users)
        success = 0
        failed = 0
        errors = []
        
        logger.info(f"🚀 Начало рассылки для {total} пользователей (фильтр: {filter_type})")
        
        for idx, (uid, username, first, last, last_active) in enumerate(users, 1):
            try:
                # Отправка сообщения
                if message.text:
                    await bot.send_message(
                        uid, 
                        message.text,
                        parse_mode=message.parse_mode
                    )
                elif message.photo:
                    await bot.send_photo(
                        uid, 
                        message.photo[-1].file_id, 
                        caption=message.caption or None,
                        parse_mode=message.parse_mode
                    )
                elif message.document:
                    await bot.send_document(
                        uid,
                        message.document.file_id,
                        caption=message.caption or None,
                        parse_mode=message.parse_mode
                    )
                else:
                    await bot.send_message(uid, "📨 Сообщение (без контента)")
                
                success += 1
                logger.debug(f"✅ {idx}/{total} - {uid} ({username or 'no_user'})")
                
                # Небольшая задержка для избежания rate limit
                await asyncio.sleep(0.03)
                
            except Exception as e:
                failed += 1
                error_msg = str(e)
                errors.append({
                    'user_id': uid,
                    'username': username,
                    'error': error_msg
                })
                logger.warning(f"❌ {idx}/{total} - {uid}: {error_msg}")
                await asyncio.sleep(0.05)
        
        logger.info(f"✅ Рассылка завершена: {success}/{total} успешно, {failed} ошибок")
        
        return {
            'total': total,
            'success': success,
            'failed': failed,
            'success_rate': (success * 100) // total if total > 0 else 0,
            'errors': errors[:10]  # Сохранить первые 10 ошибок
        }

    @staticmethod
    def format_broadcast_report(report: dict) -> str:
        """Форматировать отчёт о рассылке"""
        text = (
            "<b>📊 Отчёт о рассылке</b>\n\n"
            f"<b>Всего отправлено:</b> {report['total']}\n"
            f"<b>✅ Успешно:</b> {report['success']}\n"
            f"<b>❌ Ошибок:</b> {report['failed']}\n"
            f"<b>📈 Успешность:</b> <b>{report['success_rate']}%</b>\n"
        )
        
        if report['errors']:
            text += "\n<b>🔴 Первые ошибки:</b>\n"
            for err in report['errors'][:5]:
                username = err['username'] or f"ID{err['user_id']}"
                text += f"• @{username}: {err['error'][:50]}\n"
        
        return text


def _format_time_ago(dt: datetime) -> str:
    """Форматировать время в читаемый формат"""
    now = datetime.now()
    delta = now - dt
    
    if delta.days > 0:
        if delta.days == 1:
            return "вчера"
        elif delta.days < 7:
            return f"{delta.days} дней назад"
        elif delta.days < 30:
            weeks = delta.days // 7
            return f"{weeks} неделю назад" if weeks == 1 else f"{weeks} недель назад"
        else:
            months = delta.days // 30
            return f"{months} месяц назад" if months == 1 else f"{months} месяцев назад"
    else:
        seconds = delta.total_seconds()
        if seconds < 60:
            return "только что"
        elif seconds < 3600:
            minutes = int(seconds // 60)
            return f"{minutes} минут назад" if minutes > 1 else "минуту назад"
        else:
            hours = int(seconds // 3600)
            return f"{hours} часов назад" if hours > 1 else "часом назад"
