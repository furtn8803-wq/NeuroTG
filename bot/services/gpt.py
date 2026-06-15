import inspect
import g4f
import logging
import json
import ast
import asyncio

logger = logging.getLogger(__name__)

_last_good_provider = None

# Таймаут для g4f запросов (30 секунд максимум)
GPT_TIMEOUT = 30


async def ask_free_gpt(messages: list[dict]) -> str:
    global _last_good_provider

    preferred = [
        g4f.Provider.Yqcloud,
        g4f.Provider.OIVSCodeSer0501,
    ]

    others = [
        provider for name, provider in inspect.getmembers(g4f.Provider)
        if inspect.isclass(provider)
        and provider not in preferred
        and name != "ApiAirforce"
    ]

    if _last_good_provider:
        providers_order = [_last_good_provider] + preferred + others
    else:
        providers_order = preferred + others

    tried = set()

    for provider in providers_order:
        if provider in tried:
            continue
        tried.add(provider)

        try:
            if provider.__name__ == "ApiAirforce":
                logger.info("Пропускаю ApiAirforce")
                continue

            logger.info(f"Пробую провайдера: {provider.__name__}")

            response = await asyncio.wait_for(
                g4f.ChatCompletion.create_async(
                    model=g4f.models.gpt_4_1_mini,
                    provider=provider,
                    messages=messages,
                    stream=False
                ),
                timeout=GPT_TIMEOUT
            )

            if not response:
                continue

            # Если пришёл уже dict -> возвращаем content (если есть)
            if isinstance(response, dict):
                try:
                    return response["choices"][0]["message"]["content"]
                except Exception:
                    # нет нужного поля — возвращаем строковое представление dict
                    return json.dumps(response, ensure_ascii=False)

            # Если строка — постараемся аккуратно отделить префикс-словарь (JSON или Python-repr) от текста
            if isinstance(response, str):
                s = response.strip()

                # Быстрый путь: если нет '{' в начале — просто вернуть строку
                if not s.startswith("{"):
                    return s

                # Более надёжный парсинг: ищем валидный JSON с проверкой баланса скобок
                brace_count = 0
                json_end = -1
                
                for i, ch in enumerate(s):
                    if ch == '{':
                        brace_count += 1
                    elif ch == '}':
                        brace_count -= 1
                        if brace_count == 0:
                            json_end = i
                            break
                
                if json_end > 0:
                    candidate = s[:json_end + 1]
                    rest = s[json_end + 1:].strip()
                    
                    # Попробуем распарсить как JSON
                    try:
                        parsed = json.loads(candidate)
                        if rest:
                            return rest
                        if isinstance(parsed, dict):
                            try:
                                return parsed["choices"][0]["message"]["content"]
                            except Exception:
                                return ""
                        return ""
                    except json.JSONDecodeError:
                        pass
                
                # Если JSON парсинг не сработал — просто возвращаем исходную строку
                return s

        except Exception as e:
            logger.warning(f"Провайдер {provider.__name__} не сработал: {e}")

    return "❌ Все провайдеры сейчас недоступны."


async def ask_free_gpt_stream(messages: list[dict]):
    """
    Streaming версия ask_free_gpt.
    Yield'ит части ответа по мере получения.
    Использует только те же провайдеры что и ask_free_gpt.
    """
    global _last_good_provider

    preferred = [
        g4f.Provider.Yqcloud,
        g4f.Provider.OIVSCodeSer0501,
    ]

    if _last_good_provider and _last_good_provider in preferred:
        providers_order = [_last_good_provider] + [p for p in preferred if p != _last_good_provider]
    else:
        providers_order = preferred

    tried = set()

    for provider in providers_order:
        if provider in tried:
            continue
        tried.add(provider)

        try:
            logger.info(f"Пробую провайдера (streaming): {provider.__name__}")

            # stream=True возвращает async_generator, не нужно await
            response = g4f.ChatCompletion.create_async(
                model=g4f.models.gpt_4_1_mini,
                provider=provider,
                messages=messages,
                stream=True
            )

            if not response:
                continue

            # Обрабатываем streaming ответ
            buffer = ""
            try:
                async for chunk in response:
                    if isinstance(chunk, str):
                        buffer += chunk
                        yield chunk
                    elif isinstance(chunk, dict):
                        try:
                            content = chunk.get("choices", [{}])[0].get("delta", {}).get("content", "")
                            if content:
                                buffer += content
                                yield content
                        except Exception:
                            pass

                # Успешно получили ответ через streaming
                _last_good_provider = provider
                return
            except asyncio.TimeoutError:
                logger.warning(f"Провайдер {provider.__name__} превысил таймаут (streaming)")
                continue

        except Exception as e:
            logger.warning(f"Провайдер {provider.__name__} не сработал (streaming): {e}")
            continue

    # Если все провайдеры не сработали
    yield "❌ Все провайдеры сейчас недоступны."
