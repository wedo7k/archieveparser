"""Посты LinkedIn через поиск Google (сервис Serper.dev) — без входа в LinkedIn и без браузера.
Google находит посты с опозданием (1–7 дней) и не все, поэтому это дополнение, а не замена ПК."""
import logging
import os
import random
import re
import html
import asyncio
from urllib.parse import unquote

import aiohttp

from common import CFG, handle_post

log = logging.getLogger("google_li")
API = "https://google.serper.dev/search"


def enabled() -> bool:
    return CFG.get("google_linkedin", {}).get("enabled", True)


def _serper_on() -> bool:
    return bool(_key())


def _key() -> str:
    return os.environ.get("SERPER_API_KEY") or CFG.get("google_linkedin", {}).get("api_key", "")


def _author(title: str) -> str:
    # заголовок вида «Имя Фамилия on LinkedIn: текст…» или «Текст | Имя Фамилия»
    m = re.match(r"(.+?)\s+(?:on|в|на)\s+LinkedIn", title)
    if m:
        return m.group(1).strip()
    return title.rsplit("|", 1)[-1].strip() if "|" in title else ""


class _Blocked(Exception):
    pass


DDG = "https://html.duckduckgo.com/html/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def _clean(h: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", h)).strip()


async def _ddg(s, kw):
    """Бесплатный поиск DuckDuckGo (без ключа). Возвращает [(url, title, snippet)]."""
    async with s.post(DDG, data={"q": f"site:linkedin.com/posts {kw}", "df": "w"},
                      headers={"User-Agent": UA}) as r:
        t = await r.text()
        if r.status != 200 or "anomaly" in t.lower():
            log.warning("DuckDuckGo: временная блокировка (%s), пропускаю до следующего раза", r.status)
            raise _Blocked()
    out = []
    for blk in t.split('class="result__a"')[1:]:
        m = re.search(r'href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S)
        if not m:
            continue
        url = html.unescape(m.group(1))
        if "uddg=" in url:
            url = unquote(url.split("uddg=")[1].split("&")[0])
        sn = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', blk, re.S)
        out.append((url, _clean(m.group(2)), _clean(sn.group(1)) if sn else ""))
    return out


_serper_plain = False  # бесплатный тариф Serper не разрешает site: и фильтр по дате


async def _serper(s, kw, period):
    global _serper_plain
    for _ in range(2):
        body = ({"q": f"linkedin posts {kw}", "num": 20} if _serper_plain
                else {"q": f"site:linkedin.com/posts {kw}", "tbs": period, "num": 20})
        try:
            async with s.post(API, headers={"X-API-KEY": _key(), "Content-Type": "application/json"}, json=body) as r:
                if r.status == 400 and not _serper_plain:
                    log.info("Serper: бесплатный тариф — ищу без site:/даты")
                    _serper_plain = True
                    continue
                if r.status != 200:
                    log.warning("Serper %s: %s", r.status, (await r.text())[:200])
                    return []
                out = []
                for it in (await r.json()).get("organic", []):
                    sn = it.get("snippet", "") + (f"\n(в Google: {it['date']})" if it.get("date") else "")
                    out.append((it.get("link", ""), it.get("title", ""), sn))
                return out
        except Exception as e:
            log.warning("Serper ошибка '%s': %s", kw, e)
            return []
    return []


async def run_google_linkedin_session():
    gl = CFG.get("google_linkedin", {})
    period = gl.get("period", "qdr:w")  # qdr:d — сутки, qdr:w — неделя
    total = sent = 0
    ddg_off = False
    async with aiohttp.ClientSession() as s:
        for kw in CFG["search_queries"]:
            items = []
            try:
                if not ddg_off:
                    items += await _ddg(s, kw)
            except _Blocked:
                ddg_off = True
            except Exception as e:
                log.warning("DuckDuckGo ошибка '%s': %s", kw, e)
            if _serper_on():
                items += await _serper(s, kw, period)
            found, seen = 0, set()
            for url, title, snip in items:
                url = url.split("?")[0]
                if url in seen or ("linkedin.com/posts/" not in url and "/feed/update/" not in url):
                    continue
                seen.add(url)
                found += 1
                if await handle_post("LinkedIn (поиск)", _author(title), f"{title}\n{snip}", url):
                    sent += 1
            total += found
            log.info("Поиск→LinkedIn '%s': %d постов", kw, found)
            if ddg_off and not _serper_on():
                break
            await asyncio.sleep(random.uniform(20, 45))
    log.info("Поиск→LinkedIn: всего %d постов, %d отправлено (Google: %s)", total, sent, "да" if _serper_on() else "нет ключа")
