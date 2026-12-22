"""DOU и InGame Job: свежие вакансии дизайнеров. Бесплатно, без ключей, входа и браузера."""
import asyncio
import logging
import random
import re
import ssl
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus

import aiohttp
import certifi

from common import CFG, handle_post, match_keywords
from djinni_scraper import UA, _clean, summarize

log = logging.getLogger("jobs")
JB = CFG.get("job_boards") or {}
DOU = "https://jobs.dou.ua/vacancies/feeds/?search={}"
IGJ = "https://ingamejob.com/en/jobs?q={}"
DOU_Q = ["igaming", "gambling", "casino", "betting", "slots", "affiliate",
         "motion designer", "graphic designer", "creative designer", "video editor", "дизайнер"]
IGJ_Q = ["motion", "designer", "creative", "video", "graphic"]

# название вакансии должно быть про рекламный дизайн, а не про интерфейсы и саму игру
_GOOD = re.compile(r"motion|graphic|creative|video|visual|(?<!\w)designer|дизайнер|моушн|моушен|креатив|відео|видео", re.I)
_BAD = re.compile(r"(?<!\w)(ui|ux|product designer|web|game designer|level|engineer|developer|sound|system|"
                  r"narrative|technical|interior|3d artist|copywriter|manager|head of|продуктов|веб|інтер.єр|"
                  r"интерьер|копірайтер|копирайтер|менеджер)", re.I)
# «gameplay» здесь не считается: на сайтах про геймдев это обычные игры
_GAMB = re.compile(r"gambl|г[еэ]мбл|i-?gaming|casino|казино|(?<!\w)slots?(?!\w)|(?<!\w)слот|betting|беттинг|"
                   r"букмекер|sweepstakes|арб[иі]траж", re.I)
_seen: set[str] = set()  # уже проверенные ссылки InGame Job, чтобы не открывать их каждый раз


_dou_off = False  # DOU отказал этому адресу (403) — до перезапуска больше не спрашиваем


class _Denied(Exception):
    pass


def enabled() -> bool:
    return JB.get("enabled", True)


def title_ok(title: str) -> bool:
    bad = [w.lower() for w in CFG.get("djinni", {}).get("exclude_titles", [])]
    return bool(_GOOD.search(title)) and not _BAD.search(title) and not any(w in title.lower() for w in bad)


async def _get(s, url: str) -> str:
    async with s.get(url) as r:
        if r.status == 403:
            raise _Denied("HTTP 403")
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status}")
        return await r.text()


async def _handle(platform: str, title: str, body: str, url: str) -> bool:
    text = f"{title}\n\n{body}"
    found = match_keywords(text, "designer")  # дизайнер — по названию, гемблинг обязан быть в тексте
    if not found or not _GAMB.search(text):
        return False
    short = summarize(title, body, [w for w in found if w != "designer"])
    return await handle_post(platform, "", text, url, role="designer", display=short)


async def _dou(s):
    global _dou_off
    if _dou_off:
        return
    fresh = datetime.now(timezone.utc) - timedelta(days=JB.get("max_age_days", 14))
    jobs, failed = {}, 0
    for q in JB.get("dou_queries", DOU_Q):
        try:
            for it in ET.fromstring(await _get(s, DOU.format(quote_plus(q)))).iter("item"):
                url = (it.findtext("link") or "").split("?")[0]
                title = _clean(it.findtext("title"))
                date = it.findtext("pubDate")
                if url and title_ok(title) and not (date and parsedate_to_datetime(date) < fresh):
                    jobs[url] = (title, _clean(it.findtext("description")))
        except _Denied:
            _dou_off = True
            log.warning("DOU не пускает этот сервер (403) — источник выключен до перезапуска")
            break
        except Exception as e:
            failed += 1
            log.warning("DOU '%s' ошибка: %s %s", q, type(e).__name__, e)
        await asyncio.sleep(random.uniform(3, 6))
    sent = 0
    for url, (title, body) in jobs.items():
        sent += await _handle("DOU", title, body, url)
    log.info("DOU: %d дизайнерских вакансий, %d новых подходящих, ошибок %d", len(jobs), sent, failed)


async def _ingame(s):
    jobs, failed = {}, 0
    for q in JB.get("ingamejob_queries", IGJ_Q):
        try:
            page = await _get(s, IGJ.format(quote_plus(q)))
            for url, title in re.findall(r'<h5>\s*<a href="(https://ingamejob\.com/en/job/[^"?]+)[^>]*>(.*?)</a>', page, re.S):
                title = _clean(title)
                if title_ok(title):
                    jobs[url] = title
        except Exception as e:
            failed += 1
            log.warning("InGame Job '%s' ошибка: %s %s", q, type(e).__name__, e)
        await asyncio.sleep(random.uniform(5, 9))  # сайт просит паузу не меньше 5 секунд
    sent = 0
    for url, title in jobs.items():
        if url in _seen:
            continue
        try:
            page = await _get(s, url)
            m = re.search(r'job-view-body">(.*?)(?:job-view-similar-jobs|modal-title|</body>)', page, re.S)
            if not m:
                raise RuntimeError("не найден текст вакансии")
            sent += await _handle("InGame Job", title, re.sub(r"[ \t]*\n\s*", "\n", _clean(m.group(1))), url)
            _seen.add(url)
        except Exception as e:
            failed += 1
            log.warning("InGame Job %s ошибка: %s %s", url, type(e).__name__, e)
        await asyncio.sleep(random.uniform(5, 9))
    log.info("InGame Job: %d дизайнерских вакансий, %d новых подходящих, ошибок %d", len(jobs), sent, failed)


async def run_jobboards_session():
    ctx = ssl.create_default_context(cafile=certifi.where())
    async with aiohttp.ClientSession(headers={"User-Agent": UA}, timeout=aiohttp.ClientTimeout(total=30),
                                     connector=aiohttp.TCPConnector(ssl=ctx)) as s:
        for fn in (_dou, _ingame):
            try:
                await fn(s)
            except Exception as e:
                log.warning("%s ошибка: %s %s", fn.__name__, type(e).__name__, e)
