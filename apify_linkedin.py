"""Свежие посты LinkedIn через Apify — без входа в LinkedIn и без браузера.
Нужен APIFY_TOKEN. По умолчанию до 10 постов на запрос 2 раза в день: при 10 запросах не дороже ~$4.2 в месяц."""
import asyncio
import logging
import os
import time

import aiohttp

from common import CFG, DATA, handle_post

log = logging.getLogger("apify_li")
AP = CFG.get("apify_linkedin") or {}
ACTOR = "cornersight~linkedin-post-search"
PRICE = 0.0007  # $ за пост
STAMP = DATA / "apify_last_run.txt"


def _token() -> str:
    return (os.environ.get("APIFY_TOKEN") or AP.get("token") or "").strip()


def enabled() -> bool:
    return bool(_token()) and AP.get("enabled", True)


class _Stop(Exception):
    """Дальше запрашивать нет смысла: неверный токен или кончились деньги."""


async def _search(s, kw: str, limit: int) -> list:
    body = {"keywords": [kw], "datePosted": AP.get("period", "PAST_24_HOURS"),
            "sort": "DATE_POSTED", "maxPosts": limit}
    params = {"timeout": "180", "maxTotalChargeUsd": f"{max(0.01, limit * PRICE):.4f}"}
    async with s.post(f"https://api.apify.com/v2/acts/{ACTOR}/run-sync-get-dataset-items",
                      params=params, json=body, headers={"Authorization": f"Bearer {_token()}"}) as r:
        if r.status in (401, 402, 403):
            raise _Stop(f"{r.status}: {(await r.text())[:300]}")
        if r.status not in (200, 201):
            raise RuntimeError(f"{r.status}: {(await r.text())[:300]}")
        return await r.json()


async def run_apify_session():
    every_h = AP.get("every_hours", 12)
    # после перезапуска сервера не тратим деньги повторно
    try:
        left = every_h * 3600 - (time.time() - float(STAMP.read_text()))
    except (OSError, ValueError):
        left = 0
    if left > 60:
        log.info("Apify: недавно уже искал, следующий поиск через %.1f ч", left / 3600)
        return
    limit = int(AP.get("max_posts", 10))
    total = sent = ok = 0
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=240)) as s:
        for kw in CFG["search_queries"]:
            try:
                items = await _search(s, kw, limit)
            except _Stop as e:
                log.error("Apify: проверь APIFY_TOKEN и остаток баланса — %s", e)
                break
            except Exception as e:
                log.warning("Apify ошибка '%s': %s %s", kw, type(e).__name__, e)
                continue
            ok += 1
            found = 0
            for it in items:
                url, text = (it.get("postUrl") or "").split("?")[0], it.get("text") or ""
                if not url or not text:
                    continue
                found += 1
                try:
                    if await handle_post("LinkedIn", it.get("authorName") or "", text, url):
                        sent += 1
                except Exception as e:
                    log.warning("Apify: пост не обработан %s: %s", url, e)
            total += found
            log.info("Apify→LinkedIn '%s': %d постов", kw, found)
            await asyncio.sleep(2)
    if ok:
        STAMP.write_text(str(time.time()))
    log.info("Apify→LinkedIn: всего %d постов, %d отправлено", total, sent)
