"""Необязательный ИИ-фильтр (Claude Haiku). Выключен по умолчанию: включается в config.yaml -> ai.enabled.
Вызывается ТОЛЬКО для постов, где уже нашлось ключевое слово, поэтому тратит очень мало.
Возвращает None (пропустить пост) или dict с выжимкой."""
import json
import logging

import aiohttp

from common import CFG

log = logging.getLogger("ai")

PROMPT = """Ты фильтруешь посты из соцсетей. Нам нужны только посты, где кто-то ИЩЕТ ЛЮДЕЙ: \
вакансии и заказы. Не подходят: реклама курсов, портфолио, хвастовство работами, \
резюме и поиск работы самим автором.

Описание того, что ищем: {goal}

Пост:
\"\"\"{text}\"\"\"

Ответь ТОЛЬКО JSON без пояснений:
{{"relevant": true/false, "task": "что нужно сделать, кратко", "budget": "бюджет или пусто", \
"deadline": "срок или пусто", "contact": "контакт или пусто"}}"""


async def analyze(text: str) -> dict | None:
    ai = CFG.get("ai", {})
    if not ai.get("enabled"):
        return {}  # фильтр выключен — пропускаем всё, что прошло по словам
    try:
        async with aiohttp.ClientSession() as s:
            r = await s.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": ai["api_key"], "anthropic-version": "2023-06-01",
                         "content-type": "application/json"},
                json={"model": ai.get("model", "claude-haiku-5-5"), "max_tokens": 300,
                      "messages": [{"role": "user",
                                    "content": PROMPT.format(goal=ai.get("goal", ""), text=text[:4000])}]},
                timeout=aiohttp.ClientTimeout(total=60),
            )
            data = await r.json()
        raw = data["content"][0]["text"].strip()
        raw = raw[raw.find("{"): raw.rfind("}") + 1]
        res = json.loads(raw)
        return res if res.get("relevant") else None
    except Exception as e:
        log.warning("AI error, пропускаю пост без фильтра: %s", e)
        return {}  # если ИИ недоступен — не теряем пост
