"""Запуск всего.
  python main.py login   — открыть Chrome-профиль бота и вручную войти в Threads и LinkedIn (1 раз)
  python main.py         — работать (Telegram постоянно, Threads/LinkedIn по расписанию)
  python main.py tg      — только Telegram
  python main.py test-tg — один прогон публичных Telegram-каналов (без входа)
  python main.py test-djinni — один прогон Djinni
  python main.py djinni  — только Djinni, круглосуточно, раз в ~15 минут
  python main.py linkedin — только LinkedIn (на своём ПК; Djinni/Telegram работают на сервере)
"""
import asyncio
import datetime as dt
import logging
import os
import random
import sys

from common import CFG

log = logging.getLogger("main")


def in_active_hours() -> bool:
    a, b = CFG["schedule"]["active_hours"]
    return a <= dt.datetime.now().hour < b


async def loop_every(name, coro_fn, minutes_range, start_delay=(1, 10), always=False):
    await asyncio.sleep(random.uniform(*start_delay) * 60)
    while True:
        if always or in_active_hours():  # always=True: без ночной паузы (Djinni без входа)
            log.info("Старт сессии %s", name)
            await coro_fn()
        wait = random.uniform(*minutes_range)
        log.info("%s: следующая сессия через %.0f мин", name, wait)
        await asyncio.sleep(wait * 60)


async def login_mode():
    from browser import get_context
    ctx = await get_context()
    p1 = await ctx.new_page()
    await p1.goto("https://www.threads.com/login")
    p2 = await ctx.new_page()
    await p2.goto("https://www.linkedin.com/login")
    print("\nВойди вручную в оба сайта в открытом окне. Потом нажми Enter здесь.")
    await asyncio.get_event_loop().run_in_executor(None, input)
    await ctx.close()


async def ensure_linkedin_login():
    """Если вход в LinkedIn не выполнен — открыть окно и ждать, пока человек сам введёт почту и пароль."""
    from browser import get_context
    ctx = await get_context()
    page = await ctx.new_page()
    await page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
    await asyncio.sleep(5)
    if "/feed" in page.url:
        print("LinkedIn: вход уже выполнен.")
    else:
        await page.goto("https://www.linkedin.com/login")
        print(">>> Введи почту и пароль LinkedIn в открывшемся окне (и код, если попросит). Жду...")
        while "/feed" not in page.url:
            await asyncio.sleep(3)
        print("LinkedIn: вход выполнен! Начинаю работу.")
    await page.close()


async def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode == "login":
        return await login_mode()
    if mode == "test-threads":  # один прогон только Threads
        from threads_scraper import run_threads_session
        await run_threads_session()
        print("\nТест Threads завершён.")
        return
    if mode == "test-tg":  # один прогон публичных TG-каналов без входа
        from tg_web_scraper import run_tg_web_session
        await run_tg_web_session()
        print("\nТест Telegram завершён.")
        return
    if mode == "test-djinni":  # один прогон Djinni
        from djinni_scraper import run_djinni_session
        await run_djinni_session()
        print("\nТест Djinni завершён.")
        return
    if mode == "test":  # один прогон Threads + LinkedIn прямо сейчас, без Telegram
        from linkedin_scraper import run_linkedin_session
        from threads_scraper import run_threads_session
        await run_threads_session()
        await run_linkedin_session()
        print("\nТест завершён.")
        return

    tasks = []
    if mode == "linkedin":  # только LinkedIn, без дублей с сервером
        from linkedin_scraper import run_linkedin_session
        await ensure_linkedin_login()
        await loop_every("LinkedIn", run_linkedin_session, CFG["schedule"]["linkedin_every_min"], (0, 1))
        return
    if CFG["telegram"].get("api_id"):  # Telegram через аккаунт (нужны api_id/api_hash)
        from tg_listener import run_telegram
        tasks.append(asyncio.create_task(run_telegram()))
    if mode == "all":
        from linkedin_scraper import run_linkedin_session
        from threads_scraper import run_threads_session
        s = CFG["schedule"]
        tasks.append(asyncio.create_task(loop_every("Threads", run_threads_session, s["threads_every_min"], (1, 5))))
        tasks.append(asyncio.create_task(loop_every("LinkedIn", run_linkedin_session, s["linkedin_every_min"], (10, 30))))
    if mode in ("all", "djinni") and CFG.get("djinni", {}).get("enabled", True):
        from djinni_scraper import run_djinni_session
        tasks.append(asyncio.create_task(loop_every("Djinni", run_djinni_session,
                                                    CFG.get("djinni", {}).get("every_min", [14, 16]), (0, 0), always=True)))
    if mode == "djinni":
        on = os.environ.get("LINKEDIN_COOKIE") or os.environ.get("LINKEDIN_EMAIL")
        log.info("LinkedIn: %s%s", "ВКЛ" if on else "ВЫКЛ — нет LINKEDIN_EMAIL/LINKEDIN_PASSWORD в Railway",
                 " (через прокси)" if on and os.environ.get("LINKEDIN_PROXY") else "")
    if mode == "djinni" and (os.environ.get("LINKEDIN_COOKIE") or os.environ.get("LINKEDIN_EMAIL")):  # LinkedIn на сервере по куке
        from linkedin_scraper import run_linkedin_session
        tasks.append(asyncio.create_task(loop_every("LinkedIn", run_linkedin_session,
                                                    CFG["schedule"]["linkedin_every_min"], (1, 3))))
    if mode in ("all", "djinni"):
        import apify_linkedin
        log.info("LinkedIn через Apify: %s", "ВКЛ" if apify_linkedin.enabled() else "ВЫКЛ — нет APIFY_TOKEN")
        if apify_linkedin.enabled():  # проверка раз в 30 мин, сам поиск — раз в every_hours
            tasks.append(asyncio.create_task(loop_every(
                "Apify-LinkedIn", apify_linkedin.run_apify_session, (30, 30), (0, 1), always=True)))
    if mode in ("all", "djinni") and not apify_linkedin.enabled():  # запасной вариант, если нет Apify
        import google_linkedin
        log.info("LinkedIn через Google: %s", ("ВКЛ (DuckDuckGo" + (" + Google)" if google_linkedin._serper_on() else ", Google — нет SERPER_API_KEY)")) if google_linkedin.enabled() else "ВЫКЛ")
        if google_linkedin.enabled():
            tasks.append(asyncio.create_task(loop_every(
                "Google-LinkedIn", google_linkedin.run_google_linkedin_session,
                CFG.get("google_linkedin", {}).get("every_min", [170, 190]), (0, 1), always=True)))
    if mode in ("all", "djinni"):
        import jobboards_scraper
        log.info("DOU и InGame Job: %s", "ВКЛ" if jobboards_scraper.enabled() else "ВЫКЛ")
        if jobboards_scraper.enabled():
            tasks.append(asyncio.create_task(loop_every(
                "DOU+InGameJob", jobboards_scraper.run_jobboards_session,
                (CFG.get("job_boards") or {}).get("every_min", [55, 70]), (0, 1), always=True)))
    if mode in ("all", "djinni", "tg") and CFG.get("tg_web", {}).get("channels"):
        from tg_web_scraper import run_tg_web_session  # публичные каналы без входа
        tasks.append(asyncio.create_task(loop_every("TG-web", run_tg_web_session,
                                                    CFG["tg_web"].get("every_min", [4, 6]), (0, 0), always=True)))
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
