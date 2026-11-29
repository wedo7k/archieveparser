"""Общие вещи: конфиг, фильтр по словам, база без дублей, отправка в группу."""
import asyncio
import hashlib
import logging
import re
import sqlite3
from pathlib import Path

import aiohttp
import os
import yaml

BASE = Path(__file__).parent
_cfg_file = BASE / "config.yaml"
if not _cfg_file.exists():  # на сервере config.yaml нет: берём шаблон, а секреты из переменных окружения
    _cfg_file = BASE / "config.example.yaml"
CFG = yaml.safe_load(_cfg_file.read_text(encoding="utf-8"))
if os.environ.get("BOT_TOKEN"):
    CFG["telegram"]["bot_token"] = os.environ["BOT_TOKEN"]
if os.environ.get("TARGET_CHAT_ID"):
    CFG["telegram"]["target_chat_id"] = int(os.environ["TARGET_CHAT_ID"])
for _k, _env in (("api_id", "TG_API_ID"), ("api_hash", "TG_API_HASH"), ("session_string", "TG_SESSION")):
    if os.environ.get(_env):  # вход в TG-аккаунт для закрытых чатов (на сервере)
        CFG["telegram"][_k] = int(os.environ[_env]) if _k == "api_id" else os.environ[_env]
if os.environ.get("TG_SOURCES"):  # через запятую: username, ссылки или ID чатов
    CFG["telegram"]["sources"] = [x.strip() for x in os.environ["TG_SOURCES"].split(",") if x.strip()]
if os.environ.get("ANTHROPIC_API_KEY"):  # ключ ИИ на сервере -> фильтр включается сам
    CFG.setdefault("ai", {}).update(enabled=True, api_key=os.environ["ANTHROPIC_API_KEY"])
if os.environ.get("DEEPSEEK_API_KEY"):  # дешёвый ИИ: DeepSeek
    CFG.setdefault("ai", {}).update(enabled=True, provider="deepseek", api_key=os.environ["DEEPSEEK_API_KEY"])
DATA = Path(os.environ.get("DATA_DIR", BASE))  # на сервере — постоянный диск, чтобы не было повторов после перезапуска
DATA.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(message)s",
    handlers=[logging.StreamHandler(), logging.FileHandler(DATA / "parser.log", encoding="utf-8")],
)
log = logging.getLogger("common")


# ---------- фильтр ----------
def _rx(words):
    # слово должно начинаться с начала слова: "кц" найдёт "КЦ", но не "акции";
    # окончание любое: "креатив" найдёт "креативы"
    out = []
    for w in words:
        if w.startswith("re:"):  # точное регулярное выражение
            label = re.sub(r"\(\?<?[!=][^)]*\)|[()?\[\]\\]", "", w[3:])  # читаемое имя для группы
            out.append((label, re.compile(w[3:], re.I)))
        else:
            out.append((w, re.compile(r"(?<!\w)" + re.escape(w.lower().replace("ё", "е")))))
    return out


_kw = _rx(CFG["keywords"])
_ex = _rx(CFG.get("exclude", []))
_ex_soft = [] if CFG.get("ai", {}).get("enabled") else _rx(CFG.get("exclude_soft", []))  # с ИИ решает ИИ
_niche = _rx(CFG.get("niche_keywords", []))  # пост ОБЯЗАН быть из ниши (гемблинг и т.п.)


def match_keywords(text: str, role: str = "") -> list[str]:
    """Возвращает список найденных ключевых слов (пусто = не подходит)."""
    t = (text or "").lower().replace("ё", "е")
    if any(r.search(t) for _, r in _ex + _ex_soft):
        return []
    roles = [w for w, r in _kw if r.search(t)]
    if role:  # площадка уже сказала, что это дизайн-вакансия (Djinni: категория Motion Design и т.п.)
        roles = [role] + roles
    if not roles:
        return []
    if _niche:
        niche = [w for w, r in _niche if r.search(t)]
        if not niche:
            return []  # креатив есть, но не гемблинг — пропускаем
        return list(dict.fromkeys(roles + niche))  # без повторов
    return roles


# ---------- база ----------
_db = sqlite3.connect(DATA / "posts.db", check_same_thread=False)
_db.execute(
    "CREATE TABLE IF NOT EXISTS posts (h TEXT PRIMARY KEY, platform TEXT, url TEXT, text TEXT, "
    "ts DATETIME DEFAULT CURRENT_TIMESTAMP)"
)
_db.commit()


def _hash(platform: str, url: str, text: str) -> str:
    key = url or re.sub(r"\s+", " ", text)[:300]
    return hashlib.sha1(f"{platform}|{key}".encode()).hexdigest()


def is_new(platform: str, url: str, text: str) -> bool:
    h = _hash(platform, url, text)
    try:
        _db.execute("INSERT INTO posts (h, platform, url, text) VALUES (?,?,?,?)", (h, platform, url, text[:4000]))
        _db.commit()
        return True
    except sqlite3.IntegrityError:
        return False


# ---------- отправка ----------
_send_lock = asyncio.Lock()


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


async def send_to_group(platform: str, author: str, text: str, url: str, found: list[str]):
    tg = CFG["telegram"]
    body = text if len(text) < 3300 else text[:3300] + "…"
    msg = (
        f"<b>[{platform}]</b> {_esc(author or '')}\n"
        f"🔑 {_esc(', '.join(found))}\n\n"
        f"{_esc(body)}\n\n"
        f"{_esc(url or '')}"
    )
    if not tg.get("bot_token") or not tg.get("target_chat_id"):
        print("\n" + "=" * 60 + f"\n[{platform}] {author}  🔑 {', '.join(found)}\n{body[:800]}\n{url}\n" + "=" * 60)
        return  # бот ещё не настроен — показываем в консоли
    api = f"https://api.telegram.org/bot{tg['bot_token']}/sendMessage"
    async with _send_lock:  # по одному, чтобы не упереться в лимиты бота
        async with aiohttp.ClientSession() as s:
            r = await s.post(api, json={"chat_id": tg["target_chat_id"], "text": msg,
                                        "parse_mode": "HTML", "disable_web_page_preview": False})
            if r.status != 200:
                log.warning("Bot send failed %s: %s", r.status, await r.text())
        await asyncio.sleep(1.5)


async def notify(text: str):
    """Служебное сообщение в группу (капча, ошибки)."""
    await send_to_group("SYSTEM", "", text, "", ["—"])


async def handle_post(platform: str, author: str, text: str, url: str, role: str = "",
                      display: str | None = None) -> bool:
    """display = короткая выжимка для группы (фильтр всё равно идёт по полному тексту)."""
    found = match_keywords(text, role)
    if not (found and is_new(platform, url, text)):
        return False
    from ai_filter import analyze  # ИИ только для постов, прошедших фильтр по словам
    info = await analyze(text)
    if info is None:
        log.info("[%s] AI отсеял %s", platform, url)
        return False
    if info:
        lines = [f"📌 {info['task']}" if info.get("task") else "",
                 f"💰 {info['budget']}" if info.get("budget") else "",
                 f"⏰ {info['deadline']}" if info.get("deadline") else "",
                 f"📞 {info['contact']}" if info.get("contact") else ""]
        summary = "\n".join(l for l in lines if l)
        if summary:
            text = f"{summary}\n\n— Полный текст —\n{text}"
    log.info("[%s] match %s %s", platform, found, url)
    await send_to_group(platform, author, display or text, url, found)
    return True
