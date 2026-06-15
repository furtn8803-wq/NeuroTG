import re
import html
from urllib.parse import urlparse

import markdown2
from bs4 import NavigableString, Tag, BeautifulSoup


def md_to_telegram_html(md_text: str) -> str:
    # спойлеры до парсинга: text -> <span class="tg-spoiler">text</span>
    def _spoiler(m):
        return f'<span class="tg-spoiler">{html.escape(m.group(1))}</span>'
    preprocessed = re.sub(r'\|\|([^|]+)\|\|', _spoiler, md_text)

    # Markdown -> HTML (богатая поддержка fenced code, таблиц, зачёркивания и т.д.)
    raw_html = markdown2.markdown(
        preprocessed,
        extras=[
            "fenced-code-blocks",
            "tables",
            "strike",
            "code-friendly",
            "cuddled-lists"
        ],
    )

    # Приводим HTML к подмножеству Telegram
    soup = BeautifulSoup(raw_html, "html.parser")
    out = ''.join(_render_node(child, 0) for child in soup.contents)
    # убираем лишние пустые строки
    out = re.sub(r'\n{3,}', '\n\n', out).strip()
    return out

MAX_LEN = 4000

def split_for_telegram(text: str) -> list[str]:
    """Разбивает текст с HTML на части, правильно балансируя теги."""
    parts = []
    open_tags_stack = []  # Стек открытых тегов
    
    while len(text) > MAX_LEN:
        # Ищем ближайший перенос строки до лимита
        split_at = text.rfind("\n", 0, MAX_LEN)
        if split_at == -1:
            split_at = MAX_LEN
        
        chunk = text[:split_at]
        remaining_text = text[split_at:]
        
        # Анализируем теги в текущем куске
        temp_stack = open_tags_stack.copy()
        
        for tag_open in re.finditer(r'<(\w+)[^>]*>', chunk):
            tag_name = tag_open.group(1).lower()
            if tag_name not in ('br', 'hr', 'img'):
                temp_stack.append(tag_name)
        
        for tag_close in re.finditer(r'</(\w+)>', chunk):
            tag_name = tag_close.group(1).lower()
            if temp_stack and temp_stack[-1] == tag_name:
                temp_stack.pop()
        
        # Закрываем оставшиеся открытые теги в конце куска
        chunk_with_closes = chunk + ''.join(f'</{tag}>' for tag in reversed(temp_stack))
        parts.append(chunk_with_closes)
        
        # Обновляем стек для следующего куска
        open_tags_stack = temp_stack
        text = remaining_text
    
    # Последний кусок
    if text:
        prefix = ''.join(f'<{tag}>' for tag in open_tags_stack)
        
        temp_stack = open_tags_stack.copy()
        for tag_open in re.finditer(r'<(\w+)[^>]*>', text):
            tag_name = tag_open.group(1).lower()
            if tag_name not in ('br', 'hr', 'img'):
                temp_stack.append(tag_name)
        
        for tag_close in re.finditer(r'</(\w+)>', text):
            tag_name = tag_close.group(1).lower()
            if temp_stack and temp_stack[-1] == tag_name:
                temp_stack.pop()
        
        suffix = ''.join(f'</{tag}>' for tag in reversed(temp_stack))
        text = prefix + text + suffix
        parts.append(text)
    
    return parts

def _sanitize_url(href: str) -> str:
    if not href:
        return ''
    href = href.strip()
    p = urlparse(href)
    return href if p.scheme in ('http', 'https', 'tg', 'mailto') else ''

def balance_tags(text: str) -> str:
    """Подчищает незакрытые <code>/<pre> перед отправкой в Telegram."""
    if text.count("<code>") > text.count("</code>"):
        text += "</code>"
    if text.count("<pre>") > text.count("</pre>"):
        text += "</pre>"
    return text

def safe_truncate(text: str, max_len: int = 4096) -> str:
    """Безопасно обрезает текст, удаляя HTML-теги чтобы избежать ошибок парсинга."""
    if len(text) <= max_len:
        return text
    
    # Обрезаем текст
    truncated = text[:max_len]
    
    # Удаляем незавершённые теги с конца
    # Ищем последний открывающий тег
    last_open = truncated.rfind('<')
    if last_open != -1:
        # Проверяем если это открывающий тег (нет '/' сразу после '<')
        if last_open + 1 < len(truncated) and truncated[last_open + 1] != '/':
            # Есть незавершённый открывающий тег, обрезаем его
            truncated = truncated[:last_open].rstrip()
    
    return truncated

def strip_html(text: str) -> str:
    """Полностью удаляет все HTML-теги из текста."""
    # Простой regex для удаления всех HTML-тегов
    return re.sub(r'<[^>]+>', '', text)


def _render_list_item(li: Tag, level: int) -> str:
    parts = []
    for child in li.children:
        if isinstance(child, NavigableString):
            parts.append(html.escape(str(child), quote=False))
        elif isinstance(child, Tag) and child.name in ('ul', 'ol'):
            parts.append('\n' + _render_node(child, level))
        else:
            parts.append(_render_node(child, level))
    return ''.join(parts)

def _render_table(table: Tag) -> str:
    # заголовки
    headers = []
    thead = table.find('thead')
    if thead:
        headers = [' '.join(th.stripped_strings) for th in thead.find_all(['th','td'])]
    # строки
    rows = []
    tbody = table.find('tbody') or table
    for tr in tbody.find_all('tr'):
        row = [' '.join(td.stripped_strings) for td in tr.find_all(['td','th'])]
        if row:
            rows.append(row)
    lines = []
    if headers:
        line = ' | '.join(h.strip() for h in headers)
        lines.append(f"<b>{html.escape(line)}</b>")
    for r in rows:
        lines.append(html.escape(' | '.join(c.strip() for c in r)))
    return '\n'.join(lines) + ('\n' if lines else '')

def _render_node(node, level: int = 0) -> str:
    if isinstance(node, NavigableString):
        return html.escape(str(node), quote=False)
    if not isinstance(node, Tag):
        return ''
    name = node.name.lower()

    if name in ('strong', 'b'):
        return f"<b>{''.join(_render_node(c, level) for c in node.children)}</b>"
    if name in ('em', 'i'):
        return f"<i>{''.join(_render_node(c, level) for c in node.children)}</i>"
    if name == 'u':
        return f"<u>{''.join(_render_node(c, level) for c in node.children)}</u>"
    if name in ('s', 'strike', 'del'):
        return f"<s>{''.join(_render_node(c, level) for c in node.children)}</s>"
    if name == 'a':
        href = _sanitize_url(node.get('href', ''))
        inner = ''.join(_render_node(c, level) for c in node.children) or html.escape(href, True)
        return f'<a href="{html.escape(href, True)}">{inner}</a>' if href else inner
    if name == 'span':
        classes = set(node.get('class') or [])
        inner = ''.join(_render_node(c, level) for c in node.children)
        return f'<span class="tg-spoiler">{inner}</span>' if 'tg-spoiler' in classes else inner
    if name in ('p','div'):
        inner = ''.join(_render_node(c, level) for c in node.children).strip()
        return inner + '\n' if inner else ''
    if name in ('h1','h2','h3','h4','h5','h6'):
        inner = ''.join(_render_node(c, level) for c in node.children).strip()
        return (f"<b>{inner}</b>\n") if inner else ''
    if name == 'br':
        return '\n'
    if name in ('ul','ol'):
        lines = []
        ordered = (name == 'ol')
        start = int(node.get('start', 1) or 1)
        idx = start
        for li in node.find_all('li', recursive=False):
            bullet = f"{idx}." if ordered else "•"
            lines.append(("  " * level) + f"{bullet} " + _render_list_item(li, level + 1).strip())
            idx += 1
        return ('\n'.join(lines) + '\n') if lines else ''
    if name == 'li':  # обычно не попадёт сюда напрямую
        return _render_list_item(node, level)
    if name == 'blockquote':
        content = ''.join(_render_node(c, level) for c in node.children).strip()
        if not content:
            return ''
        quoted = '\n'.join(f'› {line}' for line in content.splitlines())
        return f"<i>{quoted}</i>\n"


    if name == 'hr':
        return "──────────\n"
    if name == 'pre':
        # оставляем только текст внутри
        code_tag = node.find('code')
        code = code_tag.get_text() if code_tag else node.get_text()
        # оставим class="language-..." если есть (безопасно)
        class_attr = ''
        if code_tag:
            classes = [c for c in (code_tag.get('class') or []) if c.startswith('language-')]
            if classes:
                class_attr = f' class="{classes[0]}"'
        return f"<pre><code{class_attr}>{html.escape(code)}</code></pre>"
    if name == 'code':
        # инлайн-код
        return f"<code>{html.escape(node.get_text())}</code>"
    if name == 'table':
        return _render_table(node)
    if name == 'img':
        alt = node.get('alt') or 'image'
        src = _sanitize_url(node.get('src',''))
        stub = f"[{alt}]"
        return f"{stub} {src}".strip()
    # неизвестные/неподдерживаемые: выкидываем теги, сохраняем контент
    return ''.join(_render_node(c, level) for c in node.children)

def _compress_text(text: str, max_len: int = 200) -> str:
    if not text:
        return ""
    text = re.sub(r"```[\s\S]*?```", "[код]", text)
    text = re.sub(r"`[^`]{1,80}`", "[код]", text)
    text = re.sub(r"https?://\S+", "[ссылка]", text)
    text = re.sub(r"^/\w+\b", "[команда]", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_len:
        text = text[:max_len-1] + "…"
    return text