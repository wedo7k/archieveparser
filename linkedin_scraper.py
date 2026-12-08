"""LinkedIn: поиск постов по ключевым словам. Осторожно: строгие лимиты, лайки только у подходящих постов и не всем."""
import datetime as dt
import logging
import random
from urllib.parse import quote

import humanize as h
from browser import _lock, check_blocked, get_context
from common import CFG, handle_post, match_keywords
from djinni_scraper import summarize
import linkedin_login

log = logging.getLogger("linkedin")
blocked = False
_sessions_today = {"date": None, "n": 0}
_likes_today = {"date": None, "n": 0}
CARDS = '[role="listitem"][componentkey^="update-card"], [data-urn^="urn:li:activity"]'
LIKE_BTN = ('button[aria-label="Состояние кнопки реакции: нет реакции"], '
            'button[aria-label*="no reaction"], button[aria-label*="Нравится"][aria-pressed="false"]')

EXTRACT_JS = r"""
() => {
  // вёрстка LinkedIn 2026: карточки role=listitem с componentkey "update-card…", ID поста спрятан в componentkey текста
  const out = [];
  for (const c of document.querySelectorAll('[role="listitem"][componentkey^="update-card"], [data-urn^="urn:li:activity"]')) {
    const t = c.querySelector('[componentkey^="translatable-commentary"]');
    const key = (t && t.getAttribute('componentkey')) || '';
    let urn = c.getAttribute('data-urn') || '';
    let m = key.match(/shareId=(\d+)/); if (m) urn = 'urn:li:share:' + m[1];
    m = key.match(/(\d{15,})/); if (!urn && m) urn = 'urn:li:ugcPost:' + m[1];
    const textEl = t || c.querySelector('.update-components-text, .break-words');
    const lines = (c.innerText || '').split('\n').map(s => s.trim()).filter(Boolean);
    const author = lines[0] && lines[0].startsWith('Публикация') ? (lines[1] || '') : (lines[0] || '');
    out.push({url: urn ? 'https://www.linkedin.com/feed/update/' + urn + '/' : '',
              author: author, text: ((textEl || c).innerText || '').trim()});
  }
  return out;
}
"""


def _can_like() -> bool:
    lc = CFG.get("linkedin_likes", {})
    if not lc.get("enabled", False):
        return False
    today = dt.date.today()
    if _likes_today["date"] != today:
        _likes_today.update(date=today, n=0)
    return _likes_today["n"] < lc.get("max_per_day", 8) and random.random() < lc.get("chance", 0.5)


COPY_HOOK_JS = """() => { if (window._copied) return; window._copied = [];
  const o = navigator.clipboard.writeText.bind(navigator.clipboard);
  navigator.clipboard.writeText = t => { window._copied.push(t); return o(t).catch(() => {}); }; }"""


async def _copy_link(page, idx: int) -> str:
    """Настоящая ссылка на пост: меню «…» -> «Скопировать ссылку на публикацию» (как человек)."""
    try:
        await page.evaluate(COPY_HOOK_JS)
        card = page.locator(CARDS).nth(idx)
        menu = card.locator('button[aria-label*="меню управления"], button[aria-label*="control menu"]').first
        await menu.scroll_into_view_if_needed()
        await h.pause(1, 3)
        await menu.click()
        await h.pause(1, 2)
        item = page.get_by_role("menuitem", name="Скопировать ссылку на публикацию")
        if not await item.count():
            item = page.get_by_role("menuitem", name="Copy link to post")
        await item.first.click()
        await h.pause(1, 2)
        got = await page.evaluate("() => (window._copied || []).pop() || ''")
        return got if got.startswith("http") else ""
    except Exception as e:
        log.warning("LinkedIn: ссылку скопировать не вышло: %s", e)
        await page.keyboard.press("Escape")
        return ""


async def _like(page, idx: int):
    """Лайк как человек: доскроллить до поста, «почитать», навести мышь и кликнуть."""
    try:
        btn = page.locator(CARDS).nth(idx).locator(LIKE_BTN).first
        if not await btn.count():
            return
        await btn.scroll_into_view_if_needed()
        await h.pause(3, 9)
        await btn.hover()
        await h.pause(0.5, 1.5)
        await btn.click()
        _likes_today["n"] += 1
        log.info("LinkedIn: лайк (%d за сегодня)", _likes_today["n"])
        await h.pause(4, 12)
    except Exception as e:
        log.warning("LinkedIn: лайк не получился: %s", e)


async def _relogin(page) -> bool:
    """Сервер с LINKEDIN_EMAIL: войти заново. Без него — как раньше: стоп до перезапуска."""
    global blocked
    if linkedin_login.enabled():
        return await linkedin_login.login(page)
    blocked = True
    return False


def _can_run_today() -> bool:
    today = dt.date.today()
    if _sessions_today["date"] != today:
        _sessions_today.update(date=today, n=0)
    return _sessions_today["n"] < CFG["limits"]["linkedin_max_sessions_per_day"]


async def run_linkedin_session():
    global blocked
    if blocked or not _can_run_today():
        return
    _sessions_today["n"] += 1
    lim = CFG["limits"]
    kws = list(CFG["search_queries"])  # все запросы каждую сессию, в случайном порядке
    random.shuffle(kws)

    async with _lock:
        ctx = await get_context()
        page = await ctx.new_page()
        try:
            # Сначала ведём себя как обычный человек: открыли ленту, полистали
            await page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
            await h.pause(5, 12)
            if await check_blocked(page, "LinkedIn") and not await _relogin(page):
                return
            await h.human_scroll(page, random.randint(2, 4))

            for kw in kws:
                url = (f"https://www.linkedin.com/search/results/content/?keywords={quote(kw)}"
                       f"&sortBy=%22date_posted%22&datePosted=%22past-24h%22")
                await page.goto(url, wait_until="domcontentloaded")
                await h.pause(6, 14)
                if await check_blocked(page, "LinkedIn"):
                    if not await _relogin(page):
                        return
                    await page.goto(url, wait_until="domcontentloaded")
                    await h.pause(6, 14)
                    if await check_blocked(page, "LinkedIn"):
                        log.warning("LinkedIn: после входа поиск снова требует вход — стоп до следующей сессии")
                        return
                await h.human_scroll(page, random.randint(*lim["scrolls_per_search"]))
                posts = await page.evaluate(EXTRACT_JS)
                if not posts:  # диагностика: что вообще показал LinkedIn
                    body = await page.evaluate("() => document.body.innerText.slice(0, 300)")
                    log.warning("LinkedIn '%s': карточек не найдено. URL=%s | %s", kw, page.url, body.replace(chr(10), ' '))
                sent = matched = 0
                for i, p in enumerate(posts):
                    found = match_keywords(p["text"])
                    matched += bool(found)
                    lines = p["text"].splitlines()
                    title = next((l for l in lines if l.strip()), "Пост")[:150]
                    body = "\n".join(lines[1:])
                    short = summarize(title, body, found) if found else None
                    if found and not p["url"]:
                        p["url"] = await _copy_link(page, i)
                    if found and not p["url"]:
                        continue  # без ссылки на сам пост не отправляем
                    if await handle_post("LinkedIn", p["author"], p["text"], p["url"], display=short):
                        sent += 1
                        if _can_like():
                            await _like(page, i)
                log.info("LinkedIn '%s': %d постов, %d по словам, %d отправлено", kw, len(posts), matched, sent)
                await h.pause(30, 70)  # пауза пауза между поисками
        except Exception as e:
            log.exception("LinkedIn error: %s", e)
        finally:
            await page.close()
