from config import ANGRY, DEF
import threading
import time

HISTORY_EXPIRATION = 600          # 10 мин
MAX_MSGS = 20                     # максимум пар "user/assistant" (+ system)
CHAR_BUDGET = 3700               # суммарный бюджет символов (без system)
BIG_MSG_CHARS = 1800              # очень длинное сообщение — храним его отдельно

PRIVATE_HISTORY = {}              # {user_id: [ {role, content}, ... ]}
LAST_USED = {}                    # {user_id: ts последнего обращения}
_history_lock = threading.RLock()  # Защита от race condition при одновременном доступе

def _trim_history(uid: int):
    """Обрезает PRIVATE_HISTORY[uid] по правилам:
       - system всегда первым
       - если последнее сообщение очень длинное — храним только system + оно
       - иначе не больше MAX_MSGS сообщений (без system)
       - и общий бюджет символов (без system) <= CHAR_BUDGET
    """
    with _history_lock:
        hist = PRIVATE_HISTORY.get(uid, [])
        if not hist:
            return
        if hist[0].get("role") != "system":
            return  # на всякий случай, но по нашему коду system всегда первый

        # 1) Если последнее сообщение очень большое — оставим только его
        if len(hist) >= 2 and len(hist[-1]["content"]) >= BIG_MSG_CHARS:
            PRIVATE_HISTORY[uid] = [hist[0], hist[-1]]
            return

        # 2) Сначала ограничим по количеству сообщений (без system)
        body = hist[1:]
        if len(body) > MAX_MSGS:
            body = body[-MAX_MSGS:]

        # 3) Затем урежем по суммарным символам
        total = 0
        trimmed = []
        for m in reversed(body):  # с конца — самые свежие
            c = len(m["content"])
            if total + c > CHAR_BUDGET:
                break
            trimmed.append(m)
            total += c
        body = list(reversed(trimmed))

        PRIVATE_HISTORY[uid] = [hist[0]] + body

def add_private_message(uid: int, mode: str, role: str, content: str):
    with _history_lock:
        history = get_private_history(uid, mode)
        history.append({"role": role, "content": content})
        _trim_history(uid)  # <<< здесь реальное урезание

def _cleanup_expired_history():
    """Периодически удаляет истории старше HISTORY_EXPIRATION (ВНИМАНИЕ: должна вызваться с _history_lock!)"""
    now = time.time()
    expired_users = [
        uid for uid, ts in LAST_USED.items()
        if now - ts > HISTORY_EXPIRATION
    ]
    for uid in expired_users:
        PRIVATE_HISTORY.pop(uid, None)
        LAST_USED.pop(uid, None)


from collections import defaultdict, deque
from datetime import datetime

# сколько последних сообщений держать в памяти
CHAT_LOG_MAX = 500  # Уменьшено для защиты от DDoS
CHAT_LOG = defaultdict(lambda: deque(maxlen=CHAT_LOG_MAX))


def reset_private_history(uid: int, mode: str):
    """Сброс истории в ЛС, с установкой system prompt по режиму"""
    with _history_lock:
        PRIVATE_HISTORY[uid] = [{"role": "system", "content": _system_for(mode)}]
        LAST_USED[uid] = time.time()


def get_private_history(uid: int, mode: str):
    """Возвращает историю, если прошло > HISTORY_EXPIRATION секунд — сбрасывает"""
    with _history_lock:
        now = time.time()
        
        # Периодически очищаем мёртвые записи (раз в 10 обращений)
        if uid % 10 == 0:
            _cleanup_expired_history()
        
        if uid in LAST_USED and now - LAST_USED[uid] > HISTORY_EXPIRATION:
            reset_private_history(uid, mode)
        
        LAST_USED[uid] = now
        return _ensure_system(uid, mode)

def _system_for(mode: str) -> str:
    return DEF if mode == "chat" else ANGRY

def _ensure_system(uid: int, mode: str):
    hist = PRIVATE_HISTORY.get(uid)
    if not hist or hist[0].get("role") != "system":
        PRIVATE_HISTORY[uid] = [{"role": "system", "content": _system_for(mode)}]
    return PRIVATE_HISTORY[uid]
