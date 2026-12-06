# Сервер: Djinni + Telegram (+ LinkedIn, если задан LINKEDIN_COOKIE)
FROM python:3.13-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tzdata libatomic1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && playwright install --with-deps chromium
COPY . .
ENV PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8 DATA_DIR=/data TZ=Europe/Kyiv
CMD ["python", "main.py", "djinni"]
