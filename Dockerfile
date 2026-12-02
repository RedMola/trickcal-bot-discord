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

# 바인드 마운트(./data)는 호스트 소유권을 그대로 가져와 컨테이너의 bot 사용자가
# 쓰지 못해 "unable to open database file" 가 날 수 있다. 호스트 디렉터리 권한
# 문제를 피하려고 루트로 실행한다(데이터는 ./data 볼륨에 그대로 보존).
# 보안이 걱정되면 `chown -R 10001:10001 ./data` 후 USER bot 을 다시 켠다.
USER root

VOLUME ["/app/data"]

# 슬래시 명령 동기화와 SQLite 파일은 /app/data 에 보존된다.
CMD ["python", "main.py"]
