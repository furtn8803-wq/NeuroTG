import os


CHANNEL_USERNAME = os.getenv("CHANNEL_USERNAME")


def build_welcome_text() -> str:
    lines = [ r""" *NeuroGram* — твой ИИ для общения и идей\.

*Зачем тебе это нужно?*  
> • Отвечает на почти любые вопросы\  
> • Помогает писать тексты и придумывать идеи\ 
> • Генерирует картинки без ограничений\  
> • Продуманный помощник для чатов\

Пользуясь этим ботом, вы автоматически принимаете наше [Пользовательское соглашение](https://telegra.ph/Polzovatelskoe-soglashenie-NeuroTGram-bot-08-26)
""" ]
    return "\n".join(lines)

WELCOME_TEXT = build_welcome_text()