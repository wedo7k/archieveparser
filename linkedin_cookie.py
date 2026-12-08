"""Один раз на своём ПК: войти в LinkedIn руками и сохранить пропуск (куку li_at) в linkedin_cookie.txt.
Содержимое файла вставить в Railway → Variables → LINKEDIN_COOKIE. Пароль никуда не сохраняется."""
import asyncio
import json

from common import BASE


async def main():
    from browser import get_context
    ctx = await get_context()
    page = await ctx.new_page()
    await page.goto("https://www.linkedin.com/login")
    print(">>> Введи почту и пароль LinkedIn в открывшемся окне (и код, если попросит). Жду...")
    while True:
        await asyncio.sleep(3)
        cookies = [c for c in await ctx.cookies("https://www.linkedin.com") if c["name"] == "li_at"]
        if cookies and "/feed" in page.url:
            break
    keep = ("li_at", "JSESSIONID", "bcookie", "bscookie", "liap", "li_rm", "lidc", "li_mc")
    full = [{k: c[k] for k in ("name", "value", "domain", "path", "secure", "httpOnly")}
            for c in await ctx.cookies("https://www.linkedin.com") if c["name"] in keep]
    (BASE / "linkedin_cookie.txt").write_text(json.dumps(full, separators=(",", ":")), encoding="utf-8")
    print("Готово! Файл linkedin_cookie.txt создан. Скопируй его содержимое в Railway -> Variables -> LINKEDIN_COOKIE.")
    print("После этого файл удали. В LinkedIn на этом ПК НЕ нажимай 'Выйти' - иначе пропуск перестанет работать.")
    await ctx.close()


if __name__ == "__main__":
    asyncio.run(main())
