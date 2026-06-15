
import sqlite3
import json
import time
import logging

logger = logging.getLogger(__name__)

class Database:
    def __init__(self, db_path='database.db'):
        self.db_path = db_path
        self.conn = None
        self.cursor = None
        self._connect()
        self._create_tables()

    def _connect(self):
        """Установить соединение с БД с обработкой ошибок"""
        try:
            self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self.cursor = self.conn.cursor()
            logger.info(f"✅ БД подключена: {self.db_path}")
        except sqlite3.Error as e:
            logger.error(f"❌ Ошибка подключения к БД: {e}")
            raise

    def _reconnect_if_needed(self):
        """Переподключиться к БД если соединение потеряно"""
        try:
            self.conn.execute("SELECT 1")
        except (sqlite3.ProgrammingError, sqlite3.OperationalError):
            logger.warning("⚠️ Соединение с БД потеряно, переподключаюсь...")
            self._connect()

    # ---------- таблицы ----------
    def _create_tables(self):
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id     INTEGER PRIMARY KEY,
                username    TEXT,
                first_name  TEXT,
                last_name   TEXT,
                full_name   TEXT,
                last_active INTEGER
            )
        ''')
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS chats (
                chat_id  INTEGER PRIMARY KEY,
                type     TEXT,
                title    TEXT,
                username TEXT
            )
        ''')
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS dialogs (
                user_id  INTEGER PRIMARY KEY,
                messages TEXT
            )
        ''')
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS chat_log (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id  INTEGER,
                user_id  INTEGER,
                username TEXT,
                text     TEXT,
                ts       INTEGER
            )
        ''')
        self.conn.commit()

    def touch_chat(self, chat_id, title, type):
        with self.conn:
            self.conn.execute("""
                INSERT INTO chats (chat_id, title, type)
                VALUES (?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title, type=excluded.type
            """, (chat_id, title, type))

    def log_message(self, chat_id, user_id, username, text, ts=None):
        """Логировать сообщение с обработкой ошибок"""
        if ts is None:
            ts = int(time.time())
        try:
            self._reconnect_if_needed()
            self.cursor.execute(
                "INSERT INTO chat_log(chat_id, user_id, username, text, ts) VALUES(?,?,?,?,?)",
                (chat_id, user_id, username, text, ts)
            )
            self.conn.commit()
        except sqlite3.Error as e:
            logger.error(f"Ошибка при логировании сообщения: {e}")
            # Попытаться переподключиться и повторить
            try:
                self._reconnect_if_needed()
                self.cursor.execute(
                    "INSERT INTO chat_log(chat_id, user_id, username, text, ts) VALUES(?,?,?,?,?)",
                    (chat_id, user_id, username, text, ts)
                )
                self.conn.commit()
            except Exception as e2:
                logger.error(f"Повторная попытка log_message не удалась: {e2}")

    # ---------- пользователи ----------
    def check_if_user_exists(self, user_id: int) -> bool:
        self.cursor.execute("SELECT 1 FROM users WHERE user_id = ?", (user_id,))
        return self.cursor.fetchone() is not None

    def add_new_user(self, user):
        """Создать юзера (только если его нет)"""
        now_ts = int(time.time())
        self.cursor.execute('''
            INSERT OR IGNORE INTO users (user_id, username, first_name, last_name, last_active)
            VALUES (?, ?, ?, ?, ?)
        ''', (user.id, user.username, user.first_name, user.last_name, now_ts))
        self.conn.commit()

    def update_user_activity(self, user_id, ts=None):
        """Обновить время активности"""
        if ts is None:
            ts = int(time.time())
        self.cursor.execute("UPDATE users SET last_active = ? WHERE user_id = ?", (ts, user_id))
        self.conn.commit()

    def touch_user(self, user):
        now_ts = int(time.time())
        full_name = f"{getattr(user, 'first_name', '')} {getattr(user, 'last_name', '')}".strip()
        self.cursor.execute('''
            INSERT INTO users (user_id, username, first_name, last_name, full_name, last_active)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
              username=COALESCE(excluded.username, users.username),
              first_name=COALESCE(excluded.first_name, users.first_name),
              last_name=COALESCE(excluded.last_name, users.last_name),
              full_name=COALESCE(excluded.full_name, users.full_name),
              last_active=excluded.last_active
        ''', (
        user.id, user.username, getattr(user, 'first_name', ''), getattr(user, 'last_name', ''), full_name, now_ts))
        self.conn.commit()

    def get_active_users_since(self, since_ts: int):
        self.cursor.execute('''
            SELECT user_id, username, first_name, last_name, last_active
            FROM users
            WHERE last_active >= ?
            ORDER BY last_active DESC
        ''', (since_ts,))
        return self.cursor.fetchall()

    def get_all_users(self):
        """Получить пользователей которые взаимодействали с ботом (группы или ЛС)"""
        self.cursor.execute('''
            SELECT DISTINCT u.user_id, u.username, u.first_name, u.last_name, u.last_active
            FROM users u
            WHERE u.user_id IN (
                SELECT DISTINCT user_id FROM chat_log
                UNION
                SELECT user_id FROM users WHERE last_active > 0
            )
            ORDER BY u.last_active DESC
        ''')
        return self.cursor.fetchall()

    def get_users_count(self):
        """Получить количество пользователей (группы + ЛС)"""
        self.cursor.execute('''
            SELECT COUNT(DISTINCT user_id) FROM users WHERE last_active > 0
        ''')
        return self.cursor.fetchone()[0]

    def get_users_active_today(self):
        """Получить активных за последние 24 часа (группы + ЛС)"""
        since = int(time.time()) - 24 * 3600
        self.cursor.execute('''
            SELECT COUNT(DISTINCT user_id) FROM users WHERE last_active >= ?
        ''', (since,))
        return self.cursor.fetchone()[0]

    def get_users_active_week(self):
        """Получить активных за последние 7 дней (группы + ЛС)"""
        since = int(time.time()) - 7 * 24 * 3600
        self.cursor.execute('''
            SELECT COUNT(DISTINCT user_id) FROM users WHERE last_active >= ?
        ''', (since,))
        return self.cursor.fetchone()[0]

    def get_users_inactive_days(self, days: int = 7):
        """Получить неактивных N дней (группы + ЛС)"""
        cutoff = int(time.time()) - days * 24 * 3600
        self.cursor.execute('''
            SELECT user_id, username, first_name, last_name, last_active 
            FROM users 
            WHERE last_active < ? AND last_active > 0
            ORDER BY last_active DESC
        ''', (cutoff,))
        return self.cursor.fetchall()

    # ---------- чаты ----------
    def upsert_chat(self, chat):
        self.cursor.execute('''
            INSERT INTO chats (chat_id, type, title, username)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
              type=excluded.type,
              title=COALESCE(excluded.title, chats.title),
              username=COALESCE(excluded.username, chats.username)
        ''', (chat.id, chat.type, getattr(chat, "title", None), getattr(chat, "username", None)))
        self.conn.commit()

    def get_all_groups(self):
        self.cursor.execute(
            "SELECT chat_id, title, username, type FROM chats WHERE type IN ('group','supergroup')"
        )
        return self.cursor.fetchall()


# ---------- логи ----------


    def get_recent_messages(self, chat_id, minutes=60, limit=250):
        since = int(time.time()) - minutes * 60
        self.cursor.execute(
            "SELECT username, text, ts FROM chat_log WHERE chat_id=? AND ts>=? ORDER BY ts ASC LIMIT ?",
            (chat_id, since, limit)
        )
        return self.cursor.fetchall()

    def cleanup_old(self, seconds: int = 3600):
        cutoff = int(time.time()) - seconds
        self.cursor.execute("DELETE FROM chat_log WHERE ts < ?", (cutoff,))
        self.conn.commit()

    # ---------- диалоги ----------
    def start_new_dialog(self, user_id):
        empty_messages = json.dumps([])
        self.cursor.execute(
            "INSERT OR REPLACE INTO dialogs (user_id, messages) VALUES (?, ?)",
            (user_id, empty_messages)
        )
        self.conn.commit()

    def get_dialog_messages(self, user_id):
        self.cursor.execute("SELECT messages FROM dialogs WHERE user_id = ?", (user_id,))
        row = self.cursor.fetchone()
        if row:
            return json.loads(row[0])
        return []

    def set_dialog_messages(self, user_id, messages):
        messages_json = json.dumps(messages)
        self.cursor.execute('''
            INSERT INTO dialogs (user_id, messages)
            VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET messages=excluded.messages
        ''', (user_id, messages_json))
        self.conn.commit()