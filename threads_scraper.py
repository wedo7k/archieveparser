"""Threads: поиск по ключевым словам через браузер, медленно, как человек."""
import logging
import random
from urllib.parse import quote

import humanize as h
from browser import _lock, check_blocked, get_context
from common import CFG, handle_post

log = logging.getLogger("threads")
blocked = False

EXTRACT_JS = r"""
() => {
  const out = [], seen = new Set();
  for (const a of document.querySelectorAll('a[href*="/post/"]')) {
    const mm = a.href.split('?')[0].match(/^(.*\/post\/[^/]+)/);
    const href = mm ? mm[1] : a.href.split('?')[0];  // без /media, /likes и т.п.
    if (seen.has(href)) continue;
    // поднимаемся до карточки поста
    let el = a;
    for (let i = 0; i < 8 && el.parentElement; i++) {
      el = el.parentElement;
      if (el.innerText && el.innerText.length > 80) break;
    }
    seen.add(href);
    const m = href.match(/threads\.(?:net|com)\/@([^/]+)/);
    out.push({url: href, author: m ? '@' + m[1] : '', text: el.innerText || ''});
  }
  return out;
}
"""


async def run_threads_session():
    global blocked
    if blocked:
        return
    lim = CFG["limits"]
    kws = random.sample(CFG["search_queries"], min(lim["threads_searches_per_session"], len(CFG["search_queries"])))
    async with _lock:
        ctx = await get_context()
        page = await ctx.new_page()
        try:
            await page.goto("https://www.threads.com/", wait_until="domcontentloaded")
            await h.pause(4, 9)
            if await check_blocked(page, "Threads"):
                blocked = True
                return
            await h.human_scroll(page, random.randint(1, 3))  # чуть полистать ленту "для вида"

            for kw in kws:
                await page.goto(f"https://www.threads.com/search?q={quote(kw)}&serp_type=default&filter=recent",
                                wait_until="domcontentloaded")
                await h.pause(4, 10)
                if await check_blocked(page, "Threads"):
                    blocked = True
                    return
                await h.human_scroll(page, random.randint(*lim["scrolls_per_search"]))
                posts = await page.evaluate(EXTRACT_JS)
                sent = 0
                for p in posts:
                    if await handle_post("Threads", p["author"], p["text"], p["url"]):
                        sent += 1
                log.info("Threads '%s': %d постов, %d новых", kw, len(posts), sent)
                await h.pause(20, 60)  # пауза между поисками
        except Exception as e:
            log.exception("Threads error: %s", e)
        finally:
            await page.close()
