"""Один постоянный профиль Chrome для Threads и LinkedIn (логин руками, куки сохраняются)."""
import asyncio
import logging
import random

from playwright.async_api import async_playwright

from common import BASE, CFG, notify

log = logging.getLogger("browser")
_pw = None
_ctx = None
_lock = asyncio.Lock()  # браузер используют по очереди, не параллельно — так естественнее


async def get_context():
    global _pw, _ctx
    if _ctx is None:
        _pw = await async_playwright().start()
        _ctx = await _pw.chromium.launch_persistent_context(
            user_data_dir=str((BASE / CFG["browser"]["profile_dir"]).resolve()),
            channel="chrome",  # настоящий установленный Chrome
            headless=CFG["browser"].get("headless", False),
            viewport={"width": random.choice([1280, 1366, 1440]), "height": random.choice([768, 800, 900])},
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
    return _ctx


BLOCK_MARKERS = ("checkpoint", "challenge", "captcha", "/authwall", "/login", "/uas/")


async def check_blocked(page, platform: str) -> bool:
    """Если видим капчу/проверку/разлогин — стоп и уведомление. Капчу НЕ обходим."""
    url = page.url.lower()
    if any(m in url for m in BLOCK_MARKERS):
        log.warning("%s: проверка/логин: %s", platform, page.url)
        await notify(f"⚠️ {platform}: требуется вход или проверка. Открой Chrome-профиль бота и пройди её вручную. "
                     f"Сессии {platform} приостановлены до перезапуска.")
        return True
    return False
