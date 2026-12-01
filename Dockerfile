FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATABASE_PATH=/app/data/trickcal.db \
    BACKUP_DIR=/app/data/backups

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN mkdir -p /app/data/backups && \
    useradd --create-home --uid 10001 bot && \
    chown -R bot:bot /app/data

USER bot

VOLUME ["/app/data"]

# 슬래시 명령 동기화와 SQLite 파일은 /app/data 에 보존된다.
CMD ["python", "main.py"]
