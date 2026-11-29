"""Показывает ID групп, где есть бот.
1) Впиши bot_token в config.yaml  2) Добавь бота в группу  3) Напиши в группе любое сообщение
4) Запусти: python get_chat_id.py"""
import json
import urllib.request
from pathlib import Path

import yaml

cfg = yaml.safe_load((Path(__file__).parent / "config.yaml").read_text(encoding="utf-8"))
token = cfg["telegram"].get("bot_token")
if not token:
    raise SystemExit("Сначала впиши bot_token в config.yaml")

data = json.load(urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getUpdates"))
chats = {}
for u in data.get("result", []):
    for key in ("message", "my_chat_member", "channel_post", "edited_message"):
        chat = (u.get(key) or {}).get("chat")
        if chat and chat["type"] != "private":
            chats[chat["id"]] = chat.get("title", "")

if not chats:
    print("Групп не найдено. Добавь бота в группу, напиши там любое сообщение и запусти ещё раз.\n"
          "Если всё равно пусто: в @BotFather -> /mybots -> бот -> Bot Settings -> Group Privacy -> Turn off.")
for cid, title in chats.items():
    print(f"Группа: {title}\n  ID: {cid}\n  -> впиши в config.yaml:  target_chat_id: {cid}")
