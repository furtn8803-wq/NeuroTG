import inspect
import g4f
import logging
from urllib.parse import quote_plus
from deep_translator import GoogleTranslator



# глобальная переменная для хранения последнего рабочего провайдера
_last_good_image_provider = None

logger = logging.getLogger(__name__)

# --- Функция перевода промта ---
async def translate_prompt(prompt: str) -> str:
    """
    Перевод промта на английский язык через GoogleTranslator.
    """
    try:
        translated = GoogleTranslator(source='auto', target='en').translate(prompt)
        logger.info(f"Промт переведен: {translated}")
        return translated
    except Exception as e:
        logger.warning(f"Ошибка перевода, возвращаю оригинал: {e}")
        return prompt


async def ask_free_image(prompt: str) -> str:
    """
    Генерация изображения через g4f с использованием только AnyProvider.
    """
    global _last_good_image_provider

    # Используем только AnyProvider
    provider = g4f.Provider.AnyProvider

    try:
        logger.info(f"🔍 Использую провайдер для image: {provider.__name__}")

        response = await g4f.ChatCompletion.create_async(
            model=g4f.models.flux_pro,
            provider=provider,
            messages=[{"role": "user", "content": prompt}],
            stream=False
        )

        # если вернулся URL или строка — всё ок
        if isinstance(response, str) and response.strip():
            _last_good_image_provider = provider
            logger.info(f"✅ Провайдер успешно отработал: {provider.__name__}")
            return response.strip()

        # иногда ответ в виде словаря с url
        if isinstance(response, dict):
            if "url" in response and response["url"]:
                _last_good_image_provider = provider
                logger.info(f"✅ Провайдер успешно отработал: {provider.__name__}")
                return response["url"]

        logger.warning("❌ Провайдер вернул пустой или некорректный ответ")
        return "❌ Провайдер вернул пустой ответ."

    except Exception as e:
        logger.error(f"❌ Провайдер {getattr(provider, 'name', provider)} не сработал: {e}")
        return "❌ Провайдер недоступен."

# --- Функция генерации через Pollinations API ---
async def ask_free_pollinations(
    prompt: str,
    width: int = 1005,
    height: int = 1005,
    model: str = "turbo",
    seed: int = -1,
    nologo: bool = False,
    private: bool = True,
    enhance: bool = True
) -> str:
    """
    Генерация изображения через Pollinations API с возможностью выбора параметров.
    """
    translated = await translate_prompt(prompt)
    encoded_prompt = quote_plus(translated)

    base_url = f"https://image.pollinations.ai/prompt/{encoded_prompt}"

    params = {
        "width": width,
        "height": height,
        "model": model,
        "seed": seed,
        "nologo": "true" if nologo else "false",
        "private": "true" if private else "false",
        "enhance": "true" if enhance else "false"
    }

    param_str = "&".join([f"{key}={value}" for key, value in params.items()])
    full_url = f"{base_url}?{param_str}"

    logger.info(f"ask_free_pollinations -> {full_url}")
    return full_url











































'''import inspect
import g4f
import logging
from urllib.parse import quote_plus
from deep_translator import GoogleTranslator



# глобальная переменная для хранения последнего рабочего провайдера
_last_good_image_provider = None

logger = logging.getLogger(__name__)

# --- Функция перевода промта ---
async def translate_prompt(prompt: str) -> str:
    """
    Перевод промта на английский язык через GoogleTranslator.
    """
    try:
        translated = GoogleTranslator(source='auto', target='en').translate(prompt)
        logger.info(f"Промт переведен: {translated}")
        return translated
    except Exception as e:
        logger.warning(f"Ошибка перевода, возвращаю оригинал: {e}")
        return prompt


async def ask_free_image(prompt: str) -> str:
    """
    Генерация изображения через g4f с системой подбора и запоминания последнего успешного провайдера.
    """
    global _last_good_image_provider

    # приоритетные провайдеры (можешь поменять порядок)
    preferred = [
        g4f.Provider.AnyProvider,

    ]

    others = [
        provider for name, provider in inspect.getmembers(g4f.Provider)
        if inspect.isclass(provider)
           and provider not in preferred
           and name not in ("ApiAirforce", "Custom")  # исключаем проблемные
    ]

    # порядок проверки: последний успешный → приоритетные → остальные
    if _last_good_image_provider:
        providers_order = [_last_good_image_provider] + preferred + others
    else:
        providers_order = preferred + others

    tried = set()

    for provider in providers_order:
        if provider in tried:
            continue
        tried.add(provider)

        try:
            logger.info(f"🔍 Пробую провайдера для image: {provider.__name__}")

            response = await g4f.ChatCompletion.create_async(
                model=g4f.models.flux_pro,
                provider=provider,
                messages=[{"role": "user", "content": prompt}],
                stream=False
            )

            # если вернулся URL или строка — всё ок
            if isinstance(response, str) and response.strip():
                _last_good_image_provider = provider
                logger.info(f"✅ Рабочий провайдер найден: {provider.__name__}")
                return response.strip()

            # иногда ответ в виде словаря с url
            if isinstance(response, dict):
                if "url" in response and response["url"]:
                    _last_good_image_provider = provider
                    logger.info(f"✅ Рабочий провайдер найден: {provider.__name__}")
                    return response["url"]

        except Exception as e:
            logger.warning(f"❌ Провайдер {getattr(provider, 'name', provider)} не сработал: {e}")

    return "❌ Все провайдеры сейчас недоступны."

# --- Функция генерации через Pollinations API ---
async def ask_free_pollinations(
    prompt: str,
    width: int = 1005,
    height: int = 1005,
    model: str = "turbo",
    seed: int = -1,
    nologo: bool = False,
    private: bool = True,
    enhance: bool = True
) -> str:
    """
    Генерация изображения через Pollinations API с возможностью выбора параметров.
    """
    translated = await translate_prompt(prompt)
    encoded_prompt = quote_plus(translated)

    base_url = f"https://image.pollinations.ai/prompt/{encoded_prompt}"

    params = {
        "width": width,
        "height": height,
        "model": model,
        "seed": seed,
        "nologo": "true" if nologo else "false",
        "private": "true" if private else "false",
        "enhance": "true" if enhance else "false"
    }

    param_str = "&".join([f"{key}={value}" for key, value in params.items()])
    full_url = f"{base_url}?{param_str}"

    logger.info(f"ask_free_pollinations -> {full_url}")
    return full_url'''