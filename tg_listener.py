"""Telegram: слушаем каналы/чаты через Telethon (твой аккаунт), совпадения шлём ботом в группу."""
import logging

from telethon import TelegramClient, events
from telethon.sessions import StringSession

from common import BASE, CFG, handle_post

log = logging.getLogger("telegram")


def _link(chat, msg_id: int) -> str:
    if getattr(chat, "username", None):
        return f"https://t.me/{chat.username}/{msg_id}"
    cid = str(getattr(chat, "id", ""))
    return f"https://t.me/c/{cid.removeprefix('-100')}/{msg_id}"


async def run_telegram():
    tg = CFG["telegram"]
    sess = StringSession(tg["session_string"]) if tg.get("session_string") else str(BASE / tg["session_name"])
    client = TelegramClient(sess, tg["api_id"], tg["api_hash"])
    await client.start()  # первый раз спросит телефон и код в консоли
    raw = [int(x) if str(x).lstrip("-").isdigit() else x for x in tg.get("sources") or []]
    sources = []
    for src in raw:  # проверяем каждый чат: видит ли его аккаунт
        try:
            ent = await client.get_entity(src)
            sources.append(ent)
            log.info("TG чат OK: %s (%s)", src, getattr(ent, "title", "") or getattr(ent, "username", ""))
        except Exception as e:
            log.warning("TG чат НЕ доступен: %s — аккаунт не состоит в нём или имя неверное (%s)", src, e)
    if raw and not sources:
        log.warning("Ни один чат из TG_SOURCES не доступен — слушаю все чаты аккаунта")
    sources = sources or None

    @client.on(events.NewMessage(chats=sources))
    async def handler(event):
        text = event.raw_text or ""
        if not text:
            return
        chat = await event.get_chat()
        if getattr(chat, "id", None) and str(chat.id) in str(tg["target_chat_id"]):
            return  # не реагируем на свою же группу
        author = getattr(chat, "title", None) or getattr(chat, "username", "") or ""
        if not await handle_post("Telegram", author, text, _link(chat, event.id)):
            log.debug("TG %s: сообщение не подошло", author)

    log.info("Telegram listener started: слушаю %s", f"{len(sources)} чатов" if sources else "все чаты аккаунта")
    await client.run_until_disconnected()
