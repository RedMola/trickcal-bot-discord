# 배포 가이드

디스코드 봇은 **게이트웨이 WebSocket 연결을 계속 유지**해야 합니다. 노트북 절전, 유휴 시 잠드는 무료 호스팅, 잠깐씩 멈추는 샌드박스에서는 연결이 끊겨 명령 응답이 `10062 Unknown interaction`으로 실패합니다. 그래서 "항상 켜져 있는 호스트"가 필요합니다.

## 1. 준비물

- 봇 토큰 (Discord Developer Portal → Bot → Reset Token)
- **Message Content Intent** 활성화 (Bot → Privileged Gateway Intents). 꺼져 있으면 봇이 안내 후 종료합니다.
- 봇 초대 시 **관리자(Administrator)** 권한으로 초대합니다. 역할 관리·채널 관리 권한이 모두 포함됩니다.

초대 URL 형식 (`<APP_ID>`만 바꿔서 사용):

```
https://discord.com/oauth2/authorize?client_id=<APP_ID>&permissions=8&scope=bot%20applications.commands
```

## 2. Docker로 실행 (권장)

```bash
git clone https://github.com/RedMola/trickcal-bot-discord.git
cd trickcal-bot-discord
cp .env.example .env
vi .env                # DISCORD_TOKEN, GUILD_ID 입력
docker compose up -d --build
docker compose logs -f bot
```

정상 기동 로그:

```
INFO trickcal: 길드 <GUILD_ID> 슬래시 명령 31개 동기화
INFO trickcal: <봇이름> 로그인 완료
```

`docker-compose.yml`에 `restart: unless-stopped`, `./data:/app/data` 볼륨, 헬스체크가 이미 들어 있어 서버 재부팅 후에도 자동으로 다시 뜹니다.

## 3. `.env` 주요 값

| 키 | 필수 | 설명 |
| --- | --- | --- |
| `DISCORD_TOKEN` | ✅ | 봇 토큰. 절대 커밋 금지 (`.env`는 gitignore 대상) |
| `GUILD_ID` | 권장 | 설정하면 그 서버에 **즉시** 슬래시 명령 동기화. 비우면 전역 동기화(최대 1시간) |
| `DATABASE_PATH` | | SQLite 경로. Docker에서는 `/app/data/trickcal.db` |
| `BACKUP_DIR` | | 백업 저장 경로. Docker에서는 `/app/data/backups` |
| `BACKUP_KEEP` | | 보관할 백업 개수 (기본 7) |
| `XP_MIN` / `XP_MAX` / `XP_COOLDOWN_SECONDS` | | 채팅 경험치 범위·쿨다운 |
| `LEVELUP_ANNOUNCE` | | 레벨업 알림 기본값 (`/설정`으로 서버별 덮어쓰기) |
| `GEAR_RANK_LEVEL_GATE` | | 장비 랭크업 사도 레벨 게이트 (기본 `true`, `false`면 레벨 조건 없음) |
| `LOG_LEVEL` | | `INFO` 기본 |

## 4. Docker 없이 (systemd)

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env && vi .env
```

`/etc/systemd/system/trickcal-bot.service`:

```ini
[Unit]
Description=Trickcal Discord bot
After=network-online.target

[Service]
WorkingDirectory=/opt/trickcal
ExecStart=/opt/trickcal/.venv/bin/python main.py
Restart=always
RestartSec=5
User=trickcal

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now trickcal-bot
journalctl -u trickcal-bot -f
```

## 5. 기존 데이터 옮기기

`data/trickcal.db` 하나면 유저·캐릭터·재화·던전 설정이 모두 넘어갑니다.

```bash
# 정지 상태에서 복사하는 게 가장 안전
docker compose stop bot
cp -a data/trickcal.db data/trickcal.db-wal data/trickcal.db-shm /경로/trickcal-bot-discord/data/
docker compose start bot
```

봇을 멈추기 어렵다면 일관성 있는 스냅샷을 만든 뒤 옮깁니다.

```bash
DATABASE_PATH=data/trickcal.db BACKUP_DIR=data/backups python scripts/backup.py
```

## 6. 업데이트

```bash
git pull
docker compose up -d --build
```

스키마 변경은 기동 시 자동 마이그레이션됩니다(현재 v3). 되돌릴 일에 대비해 업데이트 전에 `/백업` 또는 `scripts/backup.py`로 백업하세요.

## 7. 백업과 복원

- 수동: 디스코드에서 관리자 `/백업` → `BACKUP_DIR`에 파일 생성, 관리자 로그에 `backup` 기록
- 자동: 호스트 크론에 `0 4 * * * cd /opt/trickcal && .venv/bin/python scripts/backup.py` (기본 7개 보관)
- 복원: 봇 정지 → 백업 파일을 `DATABASE_PATH`로 복사 → `-wal`/`-shm` 삭제 → 기동

## 8. 라즈베리 파이 4

봇은 CPU를 거의 쓰지 않아 Pi 4로 충분합니다. **64비트 Raspberry Pi OS (Bookworm)** 기준입니다.

### Docker (권장)

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo systemctl enable --now docker
sudo usermod -aG docker $USER      # 재로그인해야 적용
git clone https://github.com/RedMola/trickcal-bot-discord.git
cd trickcal-bot-discord
cp .env.example .env && nano .env   # DISCORD_TOKEN, GUILD_ID
docker compose up -d --build
docker compose logs -f bot
```

- 첫 빌드는 Pi에서 5~10분 걸립니다(aarch64 휠을 받아 빌드).
- 1GB 모델은 빌드 중 OOM이 날 수 있습니다: `sudo dphys-swapfile setup && sudo dphys-swapfile swapon` 으로 스왑 확보.
- 부팅 후 자동 복구는 `systemctl enable docker` + compose의 `restart: unless-stopped` 조합으로 처리됩니다.

### 네이티브 (Docker 없이)

Bookworm 기본 파이썬은 3.11이고, 이 저장소는 3.11/3.12 모두 CI에서 검증합니다.

```bash
sudo apt install -y git python3-venv
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env && nano .env
.venv/bin/python main.py            # 먼저 직접 실행해 로그 확인
```

상시 실행은 4번 항목의 systemd 유닛을 그대로 쓰면 됩니다
(`ExecStart=/home/pi/trickcal-bot-discord/.venv/bin/python main.py`, `WorkingDirectory`도 동일 경로).

### SD카드 수명

SQLite는 WAL 모드로 계속 쓰기를 하므로 SD카드가 마모되면 DB도 함께 사라집니다.

- USB SSD/HDD를 `/mnt/ssd`에 마운트하고 compose 볼륨을 `- /mnt/ssd/trickcal-data:/app/data` 로 변경
- 또는 `sudo apt install log2ram` 으로 로그 쓰기 완화
- 매일 백업: `0 4 * * * cd ~/trickcal-bot-discord && .venv/bin/python scripts/backup.py`
  (Docker라면 `0 4 * * * cd ~/trickcal-bot-discord && docker compose exec -T bot python scripts/backup.py`)

### 네트워크

인바운드 포트를 열 필요가 없습니다(디스코드로 나가는 연결만 사용). SSH만 열어두면 됩니다.

## 9. 호스팅 선택

| 선택지 | 비고 |
| --- | --- |
| 집 PC / NAS (Docker) | 무료. PC가 켜져 있을 때만 동작, 재부팅 후 자동 재시작 |
| Oracle Cloud 무료 ARM VM | 무료 24/7. 디스코드 봇 용도로 가장 무난 |
| 소형 VPS (Hetzner 등) | 월 수천 원, 안정적 |
| Render/Railway 무료 티어 | ⚠️ 유휴 시 슬립 → 게이트웨이 봇에 부적합. 유료 + 영구 볼륨 필요 |
| 클라우드 개발 샌드박스 | ⚠️ 채팅이 없으면 프로세스가 멈춤 → 상시 운영 불가 |

## 10. 트러블슈팅

| 증상 | 원인 / 해결 |
| --- | --- |
| `10062 Unknown interaction` | 3초 안에 응답하지 못함. 프로세스 정지·절전·재연결 지연이 원인 → 상시 호스트로 옮기고 `restart: unless-stopped` 확인 |
| 명령이 목록에 안 보임 | `GUILD_ID` 미설정 시 전역 동기화로 최대 1시간. 디스코드 `Ctrl+R`로 새로고침 |
| 기동 직후 종료 + Intent 안내 | Developer Portal에서 Message Content Intent 활성화 |
| `database is locked` | 같은 DB 파일에 두 프로세스가 접근. 컨테이너/로컬 중 하나만 실행 |
| `unable to open database file` | DB 경로 디렉터리에 쓰기 권한이 없음. Docker 바인드 마운트(`./data`)는 호스트 소유권을 그대로 가져오므로 `chown -R 10001:10001 ./data` (또는 컨테이너를 root로 실행). Pi에서 `./data`가 root 소유로 만들어진 경우에 자주 발생 |
| 성급 역할이 안 붙음 | 봇 역할이 대상 역할보다 위에 있어야 하고 `Manage Roles` 권한 필요. `/역할동기화`로 재시도 |
| 음성 채널 보상이 안 들어옴 | `/던전설정`으로 채널이 등록됐는지 확인. 체류 보상은 10분 단위로 지급 |

## 업데이트 (라즈베리파이)

한 명령으로 최신 코드를 받아 다시 빌드·재시작합니다.

```bash
bash scripts/update.sh
```

또는 한 줄로:

```bash
cd ~/trickcal-bot-discord && git pull --ff-only && docker compose down && docker compose build --no-cache && docker compose up -d
```
