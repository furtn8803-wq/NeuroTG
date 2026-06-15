import time
from collections import defaultdict
from aiogram import BaseMiddleware
from aiogram.types import Message

_next_allowed = defaultdict(float)

def check_limit(user_id: int, tag: str, seconds: int) -> bool:
    now = time.time()
    key = (user_id, tag)
    if now < _next_allowed.get(key, 0.0):
        return False
    _next_allowed[key] = now + seconds
    return True