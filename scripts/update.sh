#!/usr/bin/env bash
set -euo pipefail

# 이 스크립트는 저장소 루트에서 실행하거나, 어디서든 호출할 수 있습니다.
cd "$(dirname "$0")/.."

echo "[1/4] 최신 코드 가져오기..."
git pull --ff-only

echo "[2/4] 기존 컨테이너 중지..."
docker compose down

echo "[3/4] 이미지 다시 빌드..."
docker compose build --no-cache

echo "[4/4] 컨테이너 시작..."
docker compose up -d

echo "업데이트 완료. 로그: docker compose logs -f bot"
