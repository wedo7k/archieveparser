# Сервер: только Djinni + публичные Telegram-каналы (без браузера и без входа)
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8 DATA_DIR=/data
CMD ["python", "main.py", "djinni"]
