from aiogram.types import ReplyKeyboardMarkup, KeyboardButton
def get_main_keyboard(_: int) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Начать чат ✏️"), KeyboardButton(text="Генерация картинок 🎨")],
            [KeyboardButton(text="Инструкция 📋"), KeyboardButton(text="О боте 🔰")],
            [KeyboardButton(text="Авторассылка 📢")],
        ],
        resize_keyboard=True,
    )
