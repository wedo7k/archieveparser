# Парсер постов: Telegram + Threads + LinkedIn → группа в Telegram

## Установка (Windows и Mac одинаково)
1. Установи Python 3.11+ (python.org) и Google Chrome.
2. В папке проекта:
   ```
   python -m venv venv
   venv\Scripts\activate          # Windows
   source venv/bin/activate       # Mac
   pip install -r requirements.txt
   playwright install chrome
   ```
3. Заполни `config.yaml`: `api_id`, `api_hash` (my.telegram.org), `bot_token` (@BotFather),
   `target_chat_id` (добавь бота в группу админом; ID можно узнать через @getidsbot), ключевые слова, источники.

## Первый запуск
```
python main.py login   # войди руками в Threads и LinkedIn, нажми Enter
python main.py         # Telegram спросит телефон и код один раз
```

## Режимы
- `python main.py` — всё
- `python main.py tg` — только Telegram

## Безопасность аккаунтов
- Скрипт только читает: никаких лайков, подписок и сообщений.
- Случайные паузы, плавный скролл, мышь, работа с 9 до 22, лимиты в `config.yaml`.
- При капче или разлогине скрипт останавливает эту платформу и пишет в группу. Проверку проходи сам.
- Для LinkedIn лучше использовать не основной аккаунт. Риск блокировки ниже, но не нулевой.

## Перенос на другой компьютер
Скопируй папку целиком, **кроме** `venv` и `chrome_profile`, затем повтори «Установку» и `login`.
Файлы `tg_session.session` и `posts.db` можно перенести, тогда не придётся заново входить в Telegram и придут только новые посты.
