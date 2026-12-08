"""Вход в LinkedIn прямо на сервере: почта и пароль из Railway Variables (LINKEDIN_EMAIL / LINKEDIN_PASSWORD).
Если LinkedIn просит код из почты — бот пишет в группу, человек отвечает командой /code 123456.
После входа профиль браузера сохраняется в /data, и дальше бот заходит сам."""
import asyncio
import logging
import os
import re

import aiohttp

from common import CFG, notify

log = logging.getLogger("linkedin_login")
PIN_INPUT = 'input[name="pin"], #input__email_verification_pin, input#input__phone_verification_pin'
WAIT_MIN = 20


def enabled() -> bool:
    return bool(os.environ.get("LINKEDIN_EMAIL") and os.environ.get("LINKEDIN_PASSWORD"))


async def _bot(method: str, **params):
    tok = CFG["telegram"].get("bot_token")
    if not tok:
        return None
    async with aiohttp.ClientSession() as s:
        async with s.post(f"https://api.telegram.org/bot{tok}/{method}", json=params) as r:
            return await r.json()


async def _skip_old_updates() -> int:
    """Пропустить старые сообщения, чтобы не взять чужой/старый код."""
    r = await _bot("getUpdates", timeout=0)
    res = (r or {}).get("result") or []
    return res[-1]["update_id"] + 1 if res else 0


async def _get_code(offset: int):
    """Ждём в группе сообщение /code 123456. Возвращает (код, новый offset)."""
    r = await _bot("getUpdates", offset=offset, timeout=25, allowed_updates=["message"])
    for u in (r or {}).get("result") or []:
        offset = u["update_id"] + 1
        msg = u.get("message") or {}
        if msg.get("chat", {}).get("id") != CFG["telegram"].get("target_chat_id"):
            continue
        m = re.search(r"/code(?:@\w+)?\s*(\d{4,8})", msg.get("text") or "")
        if m:
            return m.group(1), offset
    return None, offset


EMAIL_IN = ('input[name="session_key"], #username, input[autocomplete="username"], '
            'input[type="email"], input[autocomplete="webauthn"]')
PASS_IN = 'input[name="session_password"], #password, input[type="password"]'
OTHER_ACC = ("Войти с другой учётной записью", "Войти в другой аккаунт", "Sign in using another account",
             "Use another account", "Другая учетная запись")


async def _fill_form(page):
    """Разные варианты страницы входа LinkedIn: обычная, «с возвращением» (выбор аккаунта), сначала почта."""
    if not await page.locator(EMAIL_IN).count():
        for t in OTHER_ACC:  # страница «С возвращением» — выбрать другой аккаунт
            el = page.get_by_text(t, exact=False)
            if await el.count():
                await el.first.click()
                await asyncio.sleep(3)
                break
    email = page.locator(EMAIL_IN).first
    await email.wait_for(state="visible", timeout=20000)
    await email.click()
    await email.fill(os.environ["LINKEDIN_EMAIL"])
    await asyncio.sleep(1.2)
    pw = page.locator(PASS_IN).first
    if not await pw.is_visible():  # сначала только почта → «Далее»
        await page.keyboard.press("Enter")
        await pw.wait_for(state="visible", timeout=20000)
    await pw.click()
    await pw.fill(os.environ["LINKEDIN_PASSWORD"])
    await asyncio.sleep(0.8)
    await page.keyboard.press("Enter")


async def login(page) -> bool:
    """True — вошли (url содержит /feed)."""
    if not enabled():
        return False
    log.info("LinkedIn: вход почтой и паролем на сервере")
    await page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")
    await asyncio.sleep(4)
    if "/feed" in page.url:
        return True
    try:
        await _fill_form(page)
    except Exception as e:
        txt = await page.evaluate("() => document.body.innerText.slice(0, 400)")
        log.warning("LinkedIn: форма входа не найдена: %s (url %s) | %s", e, page.url, txt.replace(chr(10), " "))
    await asyncio.sleep(8)

    offset = await _skip_old_updates()
    asked = False
    loop = asyncio.get_event_loop()
    deadline = loop.time() + WAIT_MIN * 60
    while loop.time() < deadline:
        if "/feed" in page.url:
            log.info("LinkedIn: вход на сервере выполнен")
            await notify("✅ LinkedIn: вход на сервере выполнен, дальше бот заходит сам.")
            return True
        if "captcha" in page.url.lower() or await page.locator('iframe[src*="captcha"]').count():
            await notify("⚠️ LinkedIn показал капчу на сервере — её бот не проходит. "
                         "Запускайте LinkedIn на ПК (ЗАПУСК_LINKEDIN.bat).")
            return False
        if await page.locator(PIN_INPUT).count():
            if not asked:
                await notify(f"🔐 LinkedIn прислал код на почту. Напишите в эту группу: /code 123456 "
                             f"(ваш код). Жду {WAIT_MIN} мин.")
                asked = True
            code, offset = await _get_code(offset)
            if code:
                await page.locator(PIN_INPUT).first.fill(code)
                await asyncio.sleep(1)
                await page.keyboard.press("Enter")
                log.info("LinkedIn: код введён")
                await asyncio.sleep(8)
            continue
        if not asked and "checkpoint" in page.url:
            await notify("📱 LinkedIn просит подтвердить вход (в приложении LinkedIn или по ссылке в письме). "
                         f"Подтвердите — жду {WAIT_MIN} мин.")
            asked = True
        await asyncio.sleep(5)
    log.warning("LinkedIn: вход не завершён, url %s", page.url)
    await notify("⚠️ LinkedIn: вход на сервере не завершён (код не пришёл или неверный). Попробую позже.")
    return False
