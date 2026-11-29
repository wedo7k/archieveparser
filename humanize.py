"""Имитация человека: случайные паузы, плавный скролл, движения мыши, печать с опечатками-паузами."""
import asyncio
import random


async def pause(a: float = 2.0, b: float = 6.0):
    # треугольное распределение: чаще "средние" паузы, иногда длинные
    await asyncio.sleep(random.triangular(a, b, a + (b - a) * 0.35))


async def long_pause():
    """Иногда человек отвлекается."""
    if random.random() < 0.15:
        await asyncio.sleep(random.uniform(15, 45))


async def move_mouse(page, steps_range=(15, 35)):
    vp = page.viewport_size or {"width": 1280, "height": 800}
    x = random.randint(100, vp["width"] - 100)
    y = random.randint(100, vp["height"] - 100)
    await page.mouse.move(x, y, steps=random.randint(*steps_range))


async def human_scroll(page, times: int):
    for _ in range(times):
        # скролл несколькими маленькими колесиками
        total = random.randint(400, 900)
        done = 0
        while done < total:
            step = random.randint(60, 140)
            await page.mouse.wheel(0, step)
            done += step
            await asyncio.sleep(random.uniform(0.05, 0.25))
        if random.random() < 0.3:
            await move_mouse(page)
        if random.random() < 0.12:  # иногда чуть назад
            await page.mouse.wheel(0, -random.randint(150, 350))
        await pause(2.5, 8)  # "читаем"
        await long_pause()


async def human_type(locator, text: str):
    await locator.click()
    await pause(0.5, 1.5)
    for ch in text:
        await locator.press_sequentially(ch, delay=random.randint(70, 220))
        if random.random() < 0.05:
            await asyncio.sleep(random.uniform(0.4, 1.2))
