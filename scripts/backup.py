"""SQLite 데이터베이스를 안전하게 복사하고 오래된 백업을 정리한다.

사용 예:
    DATABASE_PATH=data/trickcal.db BACKUP_DIR=data/backups python scripts/backup.py
크론 예시 (매일 04:00 KST):
    0 4 * * * cd /opt/trickcal && .venv/bin/python scripts/backup.py >> data/backup.log 2>&1
"""

from __future__ import annotations

import os
import pathlib
import sqlite3
import sys
import time


def backup(database: pathlib.Path, directory: pathlib.Path, keep: int) -> pathlib.Path:
    if not database.exists():
        raise SystemExit(f"데이터베이스가 없습니다: {database}")
    directory.mkdir(parents=True, exist_ok=True)

    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = directory / f"{database.stem}-{stamp}.db"

    source = sqlite3.connect(database)
    try:
        destination = sqlite3.connect(target)
        try:
            # WAL 모드에서도 일관된 스냅샷을 만든다.
            source.backup(destination)
        finally:
            destination.close()
    finally:
        source.close()

    backups = sorted(directory.glob(f"{database.stem}-*.db"))
    for stale in backups[:-keep] if keep > 0 else []:
        stale.unlink(missing_ok=True)

    return target


def main() -> int:
    database = pathlib.Path(os.environ.get("DATABASE_PATH", "data/trickcal.db"))
    directory = pathlib.Path(os.environ.get("BACKUP_DIR", "data/backups"))
    keep = int(os.environ.get("BACKUP_KEEP", "7"))

    target = backup(database, directory, keep)
    print(f"backup: {target} ({target.stat().st_size} bytes, keep={keep})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
