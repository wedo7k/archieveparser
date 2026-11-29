"""Один раз на СВОЁМ компьютере: вход в Telegram-аккаунт и строка сессии для сервера (переменная TG_SESSION).
Запуск: python make_session.py  -> введите api_id, api_hash, телефон и код из Telegram."""
from telethon.sync import TelegramClient
from telethon.sessions import StringSession

api_id = int(input("api_id: "))
api_hash = input("api_hash: ").strip()
with TelegramClient(StringSession(), api_id, api_hash) as c:
    s = c.session.save()
    me = c.get_me()
open("tg_session_string.txt", "w").write(s)
print(f"\nГотово, вошли как {me.first_name}. Строка сохранена в tg_session_string.txt")
print("Вставьте её в Railway -> Variables -> TG_SESSION. Никому не пересылайте: это доступ к аккаунту.")
