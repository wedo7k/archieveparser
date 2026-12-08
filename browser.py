"""Один постоянный профиль Chrome для Threads и LinkedIn (логин руками, куки сохраняются)."""
import asyncio
import json
import logging
import os
import random
from urllib.parse import unquote, urlsplit
from pathlib import Path

from playwright.async_api import async_playwright

from common import BASE, CFG, notify

log = logging.getLogger("browser")
_pw = None
_ctx = None
_lock = asyncio.Lock()  # браузер используют по очереди, не параллельно — так естественнее


def _proxy():
    """LINKEDIN_PROXY (Railway) или файл linkedin_proxy.txt (ПК): http://логин:пароль@хост:порт"""
    raw = os.environ.get("LINKEDIN_PROXY", "").strip()
    f = BASE / "linkedin_proxy.txt"
    if not raw and f.exists():
        raw = f.read_text(encoding="utf-8").strip()
    if not raw:
        return None
    u = urlsplit(raw if "://" in raw else "http://" + raw)
    out = {"server": f"{u.scheme}://{u.hostname}:{u.port}"}
    if u.username:
        out.update(username=unquote(u.username), password=unquote(u.password or ""))
    return out


def _parse_cookie(raw: str) -> list:
    """LINKEDIN_COOKIE: либо весь набор кук (JSON из linkedin_cookie.py), либо одно значение li_at."""
    raw = raw.strip().strip('"').strip("'")
    if raw.startswith("["):
        out = []
        for c in json.loads(raw):
            c = {k: c[k] for k in ("name", "value", "domain", "path", "secure", "httpOnly") if k in c}
            c["sameSite"] = "None"
            c["secure"] = True
            out.append(c)
        return out
    return [{"name": "li_at", "value": raw, "domain": ".linkedin.com", "path": "/",
             "secure": True, "httpOnly": True, "sameSite": "None"}]


async def get_context():
    global _pw, _ctx
    if _ctx is None:
        _pw = await async_playwright().start()
        cookie = os.environ.get("LINKEDIN_COOKIE", "").strip()
        if cookie or os.environ.get("LINKEDIN_EMAIL"):  # сервер (Railway): встроенный Chromium без окна + вход по куке li_at
            profile = Path(os.environ.get("DATA_DIR", BASE)) / "browser_profile"
            extra = {"headless": True, "args": ["--disable-blink-features=AutomationControlled", "--no-sandbox"],
                     # без "HeadlessChrome" в user-agent, иначе LinkedIn гоняет по кругу редиректов
                     "user_agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
                     "locale": "ru-RU", "timezone_id": "Europe/Kyiv"}
        else:  # свой ПК: настоящий Chrome с окном
            profile = BASE / CFG["browser"]["profile_dir"]
            extra = {"channel": "chrome", "headless": CFG["browser"].get("headless", False),
                     "args": ["--disable-blink-features=AutomationControlled"]}
        _ctx = await _pw.chromium.launch_persistent_context(
            user_data_dir=str(profile.resolve()),
            viewport={"width": random.choice([1280, 1366, 1440]), "height": random.choice([768, 800, 900])},
            ignore_default_args=["--enable-automation"],
            **({"proxy": _proxy()} if _proxy() else {}),
            **extra,
        )
        if cookie and not os.environ.get("LINKEDIN_EMAIL"):  # при входе паролем храним сессию в /data
            await _ctx.clear_cookies()  # старые куки из прошлых запусков ломают вход
            await _ctx.add_cookies(_parse_cookie(cookie))
    return _ctx


BLOCK_MARKERS = ("checkpoint", "challenge", "captcha", "/authwall", "/login", "/uas/")


async def check_blocked(page, platform: str) -> bool:
    """Если видим капчу/проверку/разлогин — стоп и уведомление. Капчу НЕ обходим."""
    url = page.url.lower()
    if any(m in url for m in BLOCK_MARKERS):
        log.warning("%s: проверка/логин: %s", platform, page.url)
        if platform == "LinkedIn" and os.environ.get("LINKEDIN_EMAIL"):
            return True  # на сервере вход сделает linkedin_login, без лишнего сообщения
        how = ("Запусти ПОЛУЧИТЬ_LINKEDIN_COOKIE.bat и обнови LINKEDIN_COOKIE в Railway."
               if os.environ.get("LINKEDIN_COOKIE") else "Открой Chrome-профиль бота и пройди её вручную.")
        await notify(f"⚠️ {platform}: требуется вход или проверка. {how} "
                     f"Сессии {platform} приостановлены до перезапуска.")
        return True
    return False
