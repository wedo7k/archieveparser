"""Telegram без входа: читает ПУБЛИЧНЫЕ каналы через веб-версию t.me/s/<канал>.
Не нужны api_id, api_hash, номер и код. Минус: только открытые каналы и проверка раз в несколько минут."""
import asyncio
import html
import logging
import random
import re
import ssl

import aiohttp
import certifi

from common import CFG, handle_post, match_keywords
from djinni_scraper import summarize

log = logging.getLogger("tg_web")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
_MSG = re.compile(r'data-post="([^"]+)"([\s\S]*?)(?=data-post="|$)')
_TEXT = re.compile(r'<div class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)</div>')


def _clean(s: str) -> str:
    s = re.sub(r"<br\s*/?>", "\n", s)
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


async def run_tg_web_session():
    chans = [c.lstrip("@").split("/")[-1] for c in CFG.get("tg_web", {}).get("channels", [])]
    bad = [w.lower() for w in CFG.get("djinni", {}).get("exclude_titles", [])]
    ssl_ctx = ssl.create_default_context(cafile=certifi.where())
    async with aiohttp.ClientSession(headers={"User-Agent": UA},
                                     connector=aiohttp.TCPConnector(ssl=ssl_ctx)) as s:
        for ch in chans:
            try:
                async with s.get(f"https://t.me/s/{ch}", timeout=aiohttp.ClientTimeout(total=30)) as r:
                    page = await r.text()
                total = sent = 0
                for post_id, chunk in _MSG.findall(page):
                    m = _TEXT.search(chunk)
                    if not m:
                        continue
                    total += 1
                    text = _clean(m.group(1))
                    head = (text.strip().splitlines() or [""])[0].lower()
                    if any(w in head for w in bad):
                        continue  # баеры, аниматоры и т.п. в заголовке — не креативы
                    found = match_keywords(text)
                    lines = text.splitlines()
                    short = summarize(lines[0][:150], "\n".join(lines[1:]), found) if found else None
                    if await handle_post("Telegram", "@" + ch, text, f"https://t.me/{post_id}", display=short):
                        sent += 1
                log.info("TG @%s: %d постов, %d новых подходящих", ch, total, sent)
            except Exception as e:
                log.warning("TG @%s ошибка: %s", ch, e)
            await asyncio.sleep(random.uniform(2, 5))
