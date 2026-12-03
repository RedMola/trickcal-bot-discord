"""환경 변수 설정.

python-dotenv 의존 없이 .env 파일을 간단히 읽는다.
이미 설정된 환경 변수는 덮어쓰지 않는다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _int_env(name: str, default: int | None) -> int | None:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


_load_dotenv(Path(__file__).with_name(".env"))


@dataclass(frozen=True)
class Settings:
    token: str = os.getenv("DISCORD_TOKEN", "").strip()
    database_path: str = os.getenv("DATABASE_PATH", "data/trickcal.db").strip() or "data/trickcal.db"
    backup_dir: str = os.getenv("BACKUP_DIR", "data/backups").strip() or "data/backups"
    backup_keep: int = _int_env("BACKUP_KEEP", 7) or 7
    # 특정 서버에만 슬래시 명령을 동기화하고 싶을 때 사용 (즉시 반영됨)
    guild_id: int | None = _int_env("GUILD_ID", None)
    # 채팅 1회당 지급되는 경험치 범위
    xp_min: int = _int_env("XP_MIN", 15) or 15
    xp_max: int = _int_env("XP_MAX", 25) or 25
    # 같은 사용자에게 경험치를 주는 최소 간격(초)
    xp_cooldown: int = _int_env("XP_COOLDOWN_SECONDS", 60) or 60
    levelup_announce: bool = _bool_env("LEVELUP_ANNOUNCE", True)
    # 장비 랭크업 사도 레벨 게이트 (기본 켜짐)
    gear_rank_level_gate: bool = _bool_env("GEAR_RANK_LEVEL_GATE", True)
    log_level: str = os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO"


settings = Settings()
