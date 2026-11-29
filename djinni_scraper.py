"""Djinni: свежие вакансии из RSS по категориям (Motion Design и т.п.). Без браузера и без входа."""
import asyncio
import html
import logging
import random
import re
import ssl
import xml.etree.ElementTree as ET
from urllib.parse import quote

import aiohttp
import certifi

from common import CFG, _niche, handle_post, match_keywords

log = logging.getLogger("djinni")
RSS = "https://djinni.co/jobs/rss/?primary_keyword={}"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

_SALARY = re.compile(r"\$|€|(?<!\w)(usd|грн|uah|зп)(?!\w)|зарплат|salary|compensation|💰|ставк|оплат|"
                     r"(?<!\w)rate(?!\w)|винагород|дохід|доход", re.I)
_FORMAT = re.compile(r"remote|віддален|удален|hybrid|гібрид|гибрид|офіс|офис|office|part[- ]?time|"
                     r"full[- ]?time|freelance|фриланс|фріланс|контракт|project[- ]based|проєктн|проектн", re.I)
_EXP = re.compile(r"\d+\s*\+?\s*(-\s*\d+\s*)?(years?|рок|років|роки|лет|года|год)(?!\w)", re.I)


def _clean(s: str) -> str:
    s = re.sub(r"<br\s*/?>|</p>|</li>", "\n", s or "", flags=re.I)
    return re.sub(r"\n{3,}", "\n\n", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()


def _short(line: str, n: int = 160) -> str:
    line = re.sub(r"^[\s•·\-–—*●▪✅🔹🔸📍🕐💰️]+", "", line).strip()
    return line if len(line) <= n else line[:n].rsplit(" ", 1)[0] + "…"


def summarize(title: str, body: str, niche_words: list[str]) -> str:
    """Бесплатная выжимка без ИИ: зарплата, формат, опыт и строки про гемблинг."""
    lines = [_short(l) for l in body.split("\n") if len(l.strip()) > 3]

    def pick(rx, k):
        return [l for l in lines if rx.search(l)][:k]

    words = [w.split("|")[0].lower() for w in niche_words]
    low = lambda l: l.lower().replace("ё", "е")
    gamb = [l for l in lines if any(r.search(low(l)) for _, r in _niche)]        # сначала строки про гемблинг
    rest = [l for l in lines if l not in gamb and any(w in low(l) for w in words)]  # потом про креативы
    niche = (gamb[:2] + rest)[:3]
    out = [f"📢 {title}"]
    for icon, items in (("💰", pick(_SALARY, 1)), ("📍", pick(_FORMAT, 2)), ("🎓", pick(_EXP, 1)), ("🎰", niche)):
        for it in items:
            if it and not any(it in o for o in out):
                out.append(f"{icon} {it}")
    if not any(o.startswith("💰") for o in out):
        out.append("💰 зарплата не указана")
    return "\n".join(out)


async def run_djinni_session():
    cats = CFG.get("djinni", {}).get("categories", ["Motion Design"])
    ssl_ctx = ssl.create_default_context(cafile=certifi.where())  # свежий список сертификатов
    async with aiohttp.ClientSession(headers={"User-Agent": UA},
                                     connector=aiohttp.TCPConnector(ssl=ssl_ctx)) as s:
        strict = CFG.get("djinni", {}).get("need_creative_word", [])
        bad_titles = [w.lower() for w in CFG.get("djinni", {}).get("exclude_titles", [])]
        for cat in cats:
            role = "" if cat in strict else cat  # широкие категории: нужно слово про креативы
            try:
                async with s.get(RSS.format(quote(cat)), timeout=aiohttp.ClientTimeout(total=30)) as r:
                    xml = await r.text()
                total = sent = 0
                for it in ET.fromstring(xml).iter("item"):
                    total += 1
                    title = it.findtext("title") or ""
                    if any(w in title.lower() for w in bad_titles):
                        continue  # аниматоры внутри игр, баеры и т.п. — не креативы
                    body = _clean(it.findtext("description"))
                    text = f"{title}\n\n{body}"
                    found = match_keywords(text, role)
                    short = summarize(title, body, [w for w in found if w != cat]) if found else None
                    if await handle_post("Djinni", cat, text, it.findtext("link") or "", role=role, display=short):
                        sent += 1
                log.info("Djinni '%s': %d вакансий, %d новых подходящих", cat, total, sent)
            except Exception as e:
                log.warning("Djinni '%s' ошибка: %s", cat, e)
            await asyncio.sleep(random.uniform(3, 8))
