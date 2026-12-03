"""SQLite 저장소.

- sqlite3(동기)를 락 + asyncio.to_thread 로 감싸 이벤트 루프를 막지 않는다.
- 돈이 움직이는 작업은 BEGIN IMMEDIATE 트랜잭션 안에서 검증·갱신·원장 기록을 함께 처리한다.
- 스키마는 PRAGMA user_version 기반 마이그레이션으로 관리한다(기존 DB 자동 업그레이드).
"""

from __future__ import annotations

import asyncio
import random
import sqlite3
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, NamedTuple

import economy
import gear

SCHEMA_VERSION = 19

DUNGEON_SCHEMA = """
CREATE TABLE IF NOT EXISTS dungeon_channels (
    guild_id    INTEGER NOT NULL,
    channel_id  INTEGER NOT NULL,
    dungeon_key TEXT NOT NULL,
    PRIMARY KEY (guild_id, channel_id)
);

CREATE TABLE IF NOT EXISTS dungeon_entries (
    user_id  INTEGER NOT NULL,
    guild_id INTEGER NOT NULL,
    last_at  INTEGER NOT NULL,
    PRIMARY KEY (user_id, guild_id)
);
"""

GARDEN_SCHEMA = """
CREATE TABLE IF NOT EXISTS garden_plots (
    user_id    INTEGER NOT NULL,
    slot       INTEGER NOT NULL,
    crop_key   TEXT NOT NULL,
    planted_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, slot)
);
"""

BANQUET_SCHEMA = """
CREATE TABLE IF NOT EXISTS dishes (
    user_id  INTEGER NOT NULL,
    dish_key TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, dish_key)
);
"""

GEAR_SCHEMA = """
CREATE TABLE IF NOT EXISTS character_gear (
    character_id INTEGER NOT NULL,
    slot         INTEGER NOT NULL,
    enhance      INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (character_id, slot)
);
"""

BOARD_SCHEMA = """
CREATE TABLE IF NOT EXISTS board_paints (
    character_id INTEGER NOT NULL,
    node_key     TEXT NOT NULL,
    painted_at   INTEGER NOT NULL,
    PRIMARY KEY (character_id, node_key)
);

CREATE TABLE IF NOT EXISTS board_gates (
    character_id INTEGER PRIMARY KEY,
    gate         INTEGER NOT NULL DEFAULT 1
);
"""

PLAZA_SCHEMA = """
CREATE TABLE IF NOT EXISTS plaza_stats (
    user_id  INTEGER NOT NULL,
    stat_key TEXT NOT NULL,
    level    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, stat_key)
);

CREATE TABLE IF NOT EXISTS plaza_shining (
    user_id  INTEGER PRIMARY KEY,
    stat_key TEXT NOT NULL
);
"""

BASE_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id             INTEGER PRIMARY KEY,
    gold                INTEGER NOT NULL DEFAULT 1000,
    pollen              INTEGER NOT NULL DEFAULT 0,
    crayon              INTEGER NOT NULL DEFAULT 100,
    eleif               INTEGER NOT NULL DEFAULT 0,
    macaron             INTEGER NOT NULL DEFAULT 0,
    shukaron            INTEGER NOT NULL DEFAULT 0,
    refine_stone        INTEGER NOT NULL DEFAULT 0,
    refine_stone_mid    INTEGER NOT NULL DEFAULT 0,
    refine_stone_high   INTEGER NOT NULL DEFAULT 0,
    common_cert         INTEGER NOT NULL DEFAULT 0,
    apostle             INTEGER NOT NULL DEFAULT 0,
    marshmallow         INTEGER NOT NULL DEFAULT 0,
    marshmallow_mid     INTEGER NOT NULL DEFAULT 0,
    marshmallow_high    INTEGER NOT NULL DEFAULT 0,
    whistle             INTEGER NOT NULL DEFAULT 0,
    light               INTEGER NOT NULL DEFAULT 0,
    affinity            INTEGER NOT NULL DEFAULT 0,
    active_character_id INTEGER,
    created_at          INTEGER NOT NULL DEFAULT (unixepoch())
);

CREATE TABLE IF NOT EXISTS characters (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    name        TEXT NOT NULL,
    level       INTEGER NOT NULL DEFAULT 1,
    xp          INTEGER NOT NULL DEFAULT 0,
    star        INTEGER NOT NULL DEFAULT 1,
    aside_level INTEGER NOT NULL DEFAULT 1,
    skill_level INTEGER NOT NULL DEFAULT 1,
    gear_rank   INTEGER NOT NULL DEFAULT 1,
    role_class  TEXT NOT NULL DEFAULT '딜러',
    aside_name  TEXT NOT NULL DEFAULT '',
    personality TEXT NOT NULL DEFAULT '활발',
    created_at  INTEGER NOT NULL DEFAULT (unixepoch()),
    UNIQUE (user_id, name)
);

CREATE TABLE IF NOT EXISTS shop_items (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL UNIQUE,
    description     TEXT NOT NULL DEFAULT '',
    price_currency  TEXT NOT NULL,
    price_amount    INTEGER NOT NULL,
    reward_kind     TEXT NOT NULL,             -- 'currency' | 'xp'
    reward_currency TEXT,
    reward_amount   INTEGER NOT NULL,
    stock           INTEGER,                   -- NULL 이면 무제한
    per_user_limit  INTEGER,                   -- NULL 이면 제한 없음
    available_until INTEGER,                   -- NULL 이면 기간 제한 없음
    enabled         INTEGER NOT NULL DEFAULT 1,
    shop            TEXT NOT NULL DEFAULT 'general' -- 'general' | 'pollen'
);

CREATE TABLE IF NOT EXISTS inventory (
    user_id  INTEGER NOT NULL,
    item_id  INTEGER NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, item_id)
);

CREATE TABLE IF NOT EXISTS purchase_counts (
    user_id INTEGER NOT NULL,
    item_id INTEGER NOT NULL,
    count   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, item_id)
);

CREATE TABLE IF NOT EXISTS transactions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    kind       TEXT NOT NULL,
    currency   TEXT NOT NULL,
    amount     INTEGER NOT NULL,
    detail     TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL DEFAULT (unixepoch())
);
CREATE INDEX IF NOT EXISTS idx_transactions_user ON transactions (user_id, id DESC);

CREATE TABLE IF NOT EXISTS admin_actions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id   INTEGER NOT NULL,
    action     TEXT NOT NULL,
    target_id  INTEGER,
    detail     TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL DEFAULT (unixepoch())
);

CREATE TABLE IF NOT EXISTS quest_progress (
    user_id   INTEGER NOT NULL,
    day       TEXT NOT NULL,
    quest_key TEXT NOT NULL,
    progress  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day, quest_key)
);

CREATE TABLE IF NOT EXISTS quest_claims (
    user_id    INTEGER NOT NULL,
    day        TEXT NOT NULL,
    quest_key  TEXT NOT NULL,
    claimed_at INTEGER NOT NULL DEFAULT (unixepoch()),
    PRIMARY KEY (user_id, day, quest_key)
);

CREATE TABLE IF NOT EXISTS attendance (
    user_id INTEGER NOT NULL,
    day     TEXT NOT NULL,
    streak  INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (user_id, day)
);

CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id            INTEGER PRIMARY KEY,
    announce_channel_id INTEGER,
    xp_cooldown         INTEGER,
    levelup_announce    INTEGER,
    welcome_channel_id  INTEGER,
    leave_channel_id    INTEGER,
    welcome_message     TEXT,
    leave_message       TEXT,
    onboarding_enabled  INTEGER NOT NULL DEFAULT 1,
    leaderboard_channel_id INTEGER,
    leaderboard_message_id INTEGER
);

CREATE TABLE IF NOT EXISTS guild_role_mappings (
    guild_id INTEGER NOT NULL,
    kind     TEXT NOT NULL,
    key      TEXT NOT NULL,
    role_id  INTEGER NOT NULL,
    PRIMARY KEY (guild_id, kind, key)
);

CREATE TABLE IF NOT EXISTS seasons (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    number     INTEGER NOT NULL UNIQUE,
    started_at INTEGER NOT NULL DEFAULT (unixepoch()),
    ended_at   INTEGER
);

CREATE TABLE IF NOT EXISTS season_results (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    season_id INTEGER NOT NULL,
    rank      INTEGER NOT NULL,
    user_id   INTEGER NOT NULL,
    name      TEXT NOT NULL,
    level     INTEGER NOT NULL,
    star      INTEGER NOT NULL
);
"""

# (name, description, price_currency, price_amount, reward_kind, reward_currency,
#  reward_amount, stock, per_user_limit, duration_hours)
SHOP_SEED: list[tuple[str, str, str, int, str, str | None, int, int | None, int | None, int | None]] = [
    ("모카롱 한 봉지", "사용하면 모카롱 50개", "gold", 250, "currency", "macaron", 50, None, None, None),
    ("크레파스 세트", "사용하면 크레파스 40개", "gold", 400, "currency", "crayon", 40, None, None, None),
    ("슈카롱 결정", "사용하면 슈카롱 20개", "gold", 650, "currency", "shukaron", 20, None, None, None),
    ("하급 제련석 꾸러미", "사용하면 하급 제련석 5개", "gold", 600, "currency", "refine_stone", 5, None, None, None),
    ("중급 제련석 꾸러미", "사용하면 중급 제련석 5개", "gold", 3_000, "currency", "refine_stone_mid", 5, None, None, None),
    ("상급 제련석 꾸러미", "사용하면 상급 제련석 5개", "gold", 9_000, "currency", "refine_stone_high", 5, None, None, None),
    ("1성 공동 교단 증명서", "사용하면 1성 공동 교단 증명서 1개", "gold", 1500, "currency", "common_cert", 1, None, None, None),
    ("중급 마시멜로 꾸러미", "사용하면 중급 마시멜로 10개", "gold", 2500, "currency", "marshmallow_mid", 10, None, None, None),
    ("상급 마시멜로 꾸러미", "사용하면 상급 마시멜로 5개", "gold", 6000, "currency", "marshmallow_high", 5, None, None, None),
    ("호루라기 꾸러미", "사용하면 호루라기 5개", "gold", 6000, "currency", "whistle", 5, None, None, None),
    ("경험치 물약", "사용하면 경험치 300", "gold", 300, "xp", None, 300, None, None, None),
    ("엘리프 교환권", "사용하면 엘리프 1개", "macaron", 150, "currency", "eleif", 1, None, None, None),
    ("모카롱 특별 세트", "사용하면 모카롱 300개", "eleif", 2, "currency", "macaron", 300, None, None, None),
    ("크레파스 대용량", "사용하면 크레파스 300개", "eleif", 2, "currency", "crayon", 300, None, None, None),
    ("한정 모카롱 상자", "재고 30개 · 1인 2회 · 7일 한정", "gold", 900, "currency", "macaron", 400, 30, 2, 168),
    ("요리 랜덤 상자", "사용하면 요리 1개를 무작위로 획득", "gold", 1200, "dish", None, 1, None, None, None),
]

# 꽃가루 전용 상점. 정원에서만 얻는 꽃가루로만 구매한다.
POLLEN_SHOP_SEED: list[tuple[str, str, str, int, str, str | None, int, int | None, int | None, int | None]] = [
    ("모카롱 꽃다발", "사용하면 모카롱 50개", "pollen", 220, "currency", "macaron", 50, None, None, None),
    ("크레파스 꽃묶음", "사용하면 크레파스 40개", "pollen", 340, "currency", "crayon", 40, None, None, None),
    ("마시멜로 솜꽃", "사용하면 마시멜로 20개", "pollen", 500, "currency", "marshmallow", 20, None, None, None),
    ("중급 마시멜로 솜꽃", "사용하면 중급 마시멜로 10개", "pollen", 900, "currency", "marshmallow_mid", 10, None, None, None),
    ("상급 마시멜로 솜꽃", "사용하면 상급 마시멜로 5개", "pollen", 1800, "currency", "marshmallow_high", 5, None, None, None),
    ("빛 꽃가루", "사용하면 빛 10개", "pollen", 700, "currency", "light", 10, None, None, None),
    ("호루라기 꽃다발", "사용하면 호루라기 5개", "pollen", 1500, "currency", "whistle", 5, None, None, None),
    ("슈카롱 꽃열매", "사용하면 슈카롱 15개", "pollen", 600, "currency", "shukaron", 15, None, None, None),
    ("하급 제련석 꽃가루", "사용하면 하급 제련석 5개", "pollen", 800, "currency", "refine_stone", 5, None, None, None),
    ("중급 제련석 꽃가루", "사용하면 중급 제련석 5개", "pollen", 4_000, "currency", "refine_stone_mid", 5, None, None, None),
    ("상급 제련석 꽃가루", "사용하면 상급 제련석 5개", "pollen", 12_000, "currency", "refine_stone_high", 5, None, None, None),
    ("경험치 꽃가루", "사용하면 경험치 300", "pollen", 300, "xp", None, 300, None, None, None),
    ("엘리프 꽃씨", "사용하면 엘리프 1개", "pollen", 900, "currency", "eleif", 1, None, None, None),
    ("황금 꽃가루", "사용하면 골드 1,000개", "pollen", 1000, "currency", "gold", 1000, None, None, None),
]


class InsufficientFunds(Exception):
    """재화가 모자랄 때."""

    def __init__(self, currency: str, required: int, owned: int) -> None:
        super().__init__(f"not enough {currency}: need {required}, have {owned}")
        self.currency = currency
        self.required = required
        self.owned = owned


class UnknownItem(Exception):
    """상점에 없는 아이템일 때."""

    def __init__(self, item_id: int) -> None:
        super().__init__(f"unknown item: {item_id}")
        self.item_id = item_id


class OutOfStock(Exception):
    """재고가 다 떨어졌을 때."""


class ShopUnavailable(Exception):
    """판매 기간이 지난 아이템일 때."""


class ShopLimitReached(Exception):
    """1인 구매 한도를 넘었을 때."""


class MaxStarReached(Exception):
    """이미 5성일 때."""


class MaxAsideLevelReached(Exception):
    """어사이드 최대 레벨일 때."""


class AsideLocked(Exception):
    """보유 성급이 낮아 어사이드를 열 수 없을 때."""

    def __init__(self, required_star: int) -> None:
        super().__init__(required_star)
        self.required_star = required_star


class DishMissing(Exception):
    """대접할 요리가 없을 때."""


class MaxSkillLevelReached(Exception):
    """스킬이 이미 최대 레벨일 때."""


class SkillLevelCapped(Exception):
    """어사이드 레벨이 낮아 스킬 상한에 막혔을 때."""

    def __init__(self, cap: int, required_aside: int) -> None:
        super().__init__(f"skill cap {cap}, needs aside {required_aside}")
        self.cap = cap
        self.required_aside = required_aside


class MaxGearRankReached(Exception):
    """장비 랭크가 이미 최대일 때."""


class GearLevelTooLow(Exception):
    """사도 레벨이 낮아 장비 랭크업을 할 수 없을 때."""

    def __init__(self, required: int, level: int) -> None:
        super().__init__(f"gear rank needs level {required}, have {level}")
        self.required = required
        self.level = level


class MaxGearEnhanceReached(Exception):
    """장비 부위가 이미 최대 강화일 때."""


class GardenFull(Exception):
    """정원 밭이 모두 찼을 때."""


class BoardComplete(Exception):
    """보드의 칸을 이미 다 칠했을 때."""


class BoardGateStarLocked(Exception):
    """관문을 열기 위한 성급이 부족할 때."""

    def __init__(self, required_star: int, current_star: int) -> None:
        super().__init__(
            f"board gate needs {required_star} stars, current {current_star}"
        )
        self.required_star = required_star
        self.current_star = current_star


class BoardGateLocked(Exception):
    """앞 관문을 아직 다 칠하지 않았을 때."""


class InvalidTransfer(Exception):
    """송금할 수 없는 요청일 때."""




class QuestNotCompleted(Exception):
    """퀘스트 목표를 아직 못 채웠을 때."""


class QuestAlreadyClaimed(Exception):
    """이미 보상을 받은 퀘스트일 때."""


class AttendanceAlreadyClaimed(Exception):
    """오늘 출석을 이미 했을 때."""


def _shared_paints(paints: dict[int, set[str]], character_id: int) -> set[str]:
    """같은 유저의 다른 사도가 칠한 칸."""
    shared: set[str] = set()
    for other_id, keys in paints.items():
        if other_id != character_id:
            shared |= keys
    return shared


class PlazaMaxLevelReached(Exception):
    """광장 스탯이 이미 최대 레벨이다."""


class PlazaAlreadyShining(Exception):
    """이미 빛나라 사도로 지정된 스탯이다."""


class _Rankings(NamedTuple):
    """한 번 계산한 전투력·보드 순위와 유저별 순위 색인."""

    combat: list[dict[str, Any]]
    board: list[dict[str, Any]]
    combat_ranks: dict[int, int]
    board_ranks: dict[int, int]


class Database:
    def __init__(self, path: str | Path) -> None:
        self._path = str(path)
        self._conn: sqlite3.Connection | None = None
        self._lock = asyncio.Lock()
        # 전투력·보드 순위. 모든 유저를 훑어야 해서 한 번 계산해 두고
        # 쓰기 트랜잭션이 시작될 때 버린다(_tx_begin).
        self._ranking_cache: _Rankings | None = None

    # ------------------------------------------------------------------ 수명주기

    async def connect(self) -> None:
        await asyncio.to_thread(self._connect_sync)

    async def close(self) -> None:
        async with self._lock:
            await asyncio.to_thread(self._close_sync)

    def _connect_sync(self) -> None:
        if self._path != ":memory:":
            db_path = Path(self._path).expanduser()
            try:
                db_path.parent.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise RuntimeError(
                    f"DB 디렉터리를 만들 수 없습니다: {db_path.parent} ({exc})"
                ) from exc
            try:
                conn = sqlite3.connect(self._path, isolation_level=None, check_same_thread=False)
            except sqlite3.OperationalError as exc:
                raise RuntimeError(
                    "DB 파일을 열 수 없습니다. 경로/권한을 확인하세요: "
                    f"{db_path} ({exc}). Docker 라면 호스트 ./data 디렉터리가 "
                    "컨테이너 사용자에게 쓰기 가능해야 합니다 (chown -R 10001:10001 ./data)."
                ) from exc
        else:
            conn = sqlite3.connect(self._path, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        self._conn = conn
        self._ranking_cache = None
        self._migrate_sync()

    def _close_sync(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("database is not connected")
        return self._conn

    async def _run(self, func: Callable[..., Any], *args: Any) -> Any:
        async with self._lock:
            return await asyncio.to_thread(func, *args)

    # ------------------------------------------------------------------ 마이그레이션

    def _migrate_sync(self) -> None:
        self.conn.executescript(BASE_SCHEMA)
        self.conn.executescript(DUNGEON_SCHEMA)
        self.conn.executescript(GARDEN_SCHEMA)
        self.conn.executescript(BANQUET_SCHEMA)
        self.conn.executescript(GEAR_SCHEMA)
        self.conn.executescript(BOARD_SCHEMA)
        self.conn.executescript(PLAZA_SCHEMA)
        self.conn.execute("DROP TABLE IF EXISTS boards")

        user_columns = {row["name"] for row in self.conn.execute("PRAGMA table_info(users)")}
        if "active_character_id" not in user_columns:
            self.conn.execute("ALTER TABLE users ADD COLUMN active_character_id INTEGER")

        # v2 -> v3: 던전 재화 2종 / v14 -> v15: 꽃가루 /
        # v15 -> v16: 공동 교단 증명서와 중급·상급 마시멜로 추가 /
        # v16 -> v17: 장비 강화 재료(제련석) 추가.
        for column in (
            "apostle",
            "marshmallow",
            "pollen",
            "common_cert",
            "marshmallow_mid",
            "marshmallow_high",
            "refine_stone",
            "refine_stone_mid",
            "refine_stone_high",
            "whistle",
            "light",
        ):
            if column not in user_columns:
                self.conn.execute(
                    f"ALTER TABLE users ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0"
                )

        # v4 -> v5: 캐릭터 스킬 레벨
        character_columns = {
            row["name"] for row in self.conn.execute("PRAGMA table_info(characters)")
        }
        if "skill_level" not in character_columns:
            self.conn.execute(
                "ALTER TABLE characters ADD COLUMN skill_level INTEGER NOT NULL DEFAULT 1"
            )

        # v13 -> v14: 장비 랭크
        if "gear_rank" not in character_columns:
            self.conn.execute(
                "ALTER TABLE characters ADD COLUMN gear_rank INTEGER NOT NULL DEFAULT 1"
            )

        # v16 -> v17: 기존 사도의 장비 6부위 행을 강화 0으로 채운다.
        self.conn.execute(
            "INSERT OR IGNORE INTO character_gear (character_id, slot) "
            "SELECT characters.id, slots.slot FROM characters CROSS JOIN ("
            "SELECT 1 AS slot UNION ALL SELECT 2 UNION ALL SELECT 3 "
            "UNION ALL SELECT 4 UNION ALL SELECT 5 UNION ALL SELECT 6) AS slots"
        )

        # v9 -> v10: 역할군·어사이드 이름·성격
        for column, ddl in (
            ("role_class", "TEXT NOT NULL DEFAULT '딜러'"),
            ("aside_name", "TEXT NOT NULL DEFAULT ''"),
            ("personality", "TEXT NOT NULL DEFAULT '활발'"),
        ):
            if column not in character_columns:
                self.conn.execute(f"ALTER TABLE characters ADD COLUMN {column} {ddl}")

        # v11 -> v12: 환영/퇴장 인사 채널·메시지 설정.
        guild_settings_columns = {
            row["name"] for row in self.conn.execute("PRAGMA table_info(guild_settings)")
        }
        for column, ddl in (
            ("welcome_channel_id", "INTEGER"),
            ("leave_channel_id", "INTEGER"),
            ("welcome_message", "TEXT"),
            ("leave_message", "TEXT"),
            ("onboarding_enabled", "INTEGER NOT NULL DEFAULT 1"),
            ("leaderboard_channel_id", "INTEGER"),
            ("leaderboard_message_id", "INTEGER"),
        ):
            if column not in guild_settings_columns:
                self.conn.execute(f"ALTER TABLE guild_settings ADD COLUMN {column} {ddl}")

        # v10 -> v11: 쓰지 않는 customized 컬럼 정리.
        # 구버전 SQLite(3.35 미만, 예: 라즈베리파이 OS 구버전)는 DROP COLUMN 을
        # 지원하지 않으므로 실패해도 기동이 막히지 않도록 무시한다. 컬럼이 남아도
        # 코드에서는 참조하지 않는다.
        if "customized" in character_columns:
            try:
                self.conn.execute("ALTER TABLE characters DROP COLUMN customized")
            except sqlite3.Error:
                pass

        # v6 -> v7: 호감도를 캐릭터에서 유저로 옮긴다.
        if "affinity" not in user_columns:
            self.conn.execute(
                "ALTER TABLE users ADD COLUMN affinity INTEGER NOT NULL DEFAULT 0"
            )
        if "affinity" in character_columns:
            self.conn.execute(
                "UPDATE users SET affinity = COALESCE("
                "(SELECT MAX(affinity) FROM characters WHERE characters.user_id = users.user_id), 0)"
            )
            try:
                self.conn.execute("ALTER TABLE characters DROP COLUMN affinity")
            except sqlite3.Error:
                pass

        shop_columns = {row["name"] for row in self.conn.execute("PRAGMA table_info(shop_items)")}
        for column in ("stock", "per_user_limit", "available_until"):
            if column not in shop_columns:
                self.conn.execute(f"ALTER TABLE shop_items ADD COLUMN {column} INTEGER")
        if "shop" not in shop_columns:
            self.conn.execute(
                "ALTER TABLE shop_items ADD COLUMN shop TEXT NOT NULL DEFAULT 'general'"
            )

        # v0 -> v2: users 테이블에 있던 성장 정보를 캐릭터로 옮긴다.
        if {"level", "xp", "star", "aside_level"} <= user_columns:
            legacy = self.conn.execute(
                "SELECT user_id, level, xp, star, aside_level, active_character_id FROM users"
            ).fetchall()
            for row in legacy:
                if row["active_character_id"] is not None:
                    continue
                existing = self.conn.execute(
                    "SELECT id FROM characters WHERE user_id = ? ORDER BY id LIMIT 1",
                    (row["user_id"],),
                ).fetchone()
                if existing is None:
                    cursor = self.conn.execute(
                        "INSERT INTO characters (user_id, name, level, xp, star, aside_level) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            row["user_id"],
                            "트릭컬",
                            row["level"],
                            row["xp"],
                            row["star"],
                            row["aside_level"],
                        ),
                    )
                    character_id = cursor.lastrowid
                else:
                    character_id = existing["id"]
                self.conn.execute(
                    "UPDATE users SET active_character_id = ? WHERE user_id = ?",
                    (character_id, row["user_id"]),
                )

        # v15 -> v16: 표시명이 바뀐 상점 아이템을 기존 재고·판매기간을 잃지 않고 옮긴다.
        # 새 이름이 이미 있으면 중복을 만들지 않도록 예전 행만 정리한다.
        for old_name, new_name in (
            ("크레용 세트", "크레파스 세트"),
            ("크레용 대용량", "크레파스 대용량"),
            ("크레용 꽃묶음", "크레파스 꽃묶음"),
            ("제련석 꾸러미", "하급 제련석 꾸러미"),
            ("제련석 꽃가루", "하급 제련석 꽃가루"),
            ("고급 마시멜로 꾸러미", "상급 마시멜로 꾸러미"),
            ("고급 마시멜로 솜꽃", "상급 마시멜로 솜꽃"),
        ):
            old = self.conn.execute(
                "SELECT id FROM shop_items WHERE name = ?", (old_name,)
            ).fetchone()
            if old is None:
                continue
            exists = self.conn.execute(
                "SELECT 1 FROM shop_items WHERE name = ?", (new_name,)
            ).fetchone()
            if exists:
                # 새 이름이 이미 있으면 예전 행은 재고·구매 기록을 보존한 채 숨긴다.
                self.conn.execute(
                    "UPDATE shop_items SET enabled = 0 WHERE id = ?", (old["id"],)
                )
            else:
                self.conn.execute(
                    "UPDATE shop_items SET name = ? WHERE id = ?", (new_name, old["id"])
                )

        self._seed_items()

        if not self.conn.execute("SELECT 1 FROM seasons LIMIT 1").fetchone():
            self.conn.execute("INSERT INTO seasons (number) VALUES (1)")

        self.conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def _seed_items(self) -> None:
        now = int(time.time())
        for seed, shop in ((SHOP_SEED, "general"), (POLLEN_SHOP_SEED, "pollen")):
            for item in seed:
                available_until = now + item[9] * 3600 if item[9] else None
                self.conn.execute(
                    "INSERT INTO shop_items "
                    "(name, description, price_currency, price_amount, reward_kind, "
                    " reward_currency, reward_amount, stock, per_user_limit, "
                    " available_until, shop) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(name) DO UPDATE SET "
                    "description = excluded.description, "
                    "price_currency = excluded.price_currency, "
                    "price_amount = excluded.price_amount, "
                    "reward_kind = excluded.reward_kind, "
                    "reward_currency = excluded.reward_currency, "
                    "reward_amount = excluded.reward_amount, "
                    "shop = excluded.shop",
                    (*item[:9], available_until, shop),
                )

    # ------------------------------------------------------------------ 공통 헬퍼

    def _fetch_user(self, user_id: int) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if row is None:
            raise RuntimeError(f"user row missing: {user_id}")
        return dict(row)

    def _ensure_user(self, user_id: int) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if row is None:
            self.conn.execute(
                "INSERT OR IGNORE INTO users (user_id, gold, crayon) VALUES (?, ?, ?)",
                (
                    user_id,
                    economy.STARTING_BALANCE["gold"],
                    economy.STARTING_BALANCE["crayon"],
                ),
            )
            row = self.conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return dict(row)

    def _fetch_character(self, character_id: int) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM characters WHERE id = ?", (character_id,)).fetchone()
        if row is None:
            raise RuntimeError(f"character row missing: {character_id}")
        return self._attach_gear(dict(row))

    def _attach_gear(self, character: dict[str, Any]) -> dict[str, Any]:
        """장비 6부위 강화 상태와 장비 전투력을 캐릭터 정보에 붙인다."""
        enhances = self._gear_rows_sync(character["id"])
        character["gear_enhance"] = dict(enhances)
        character["gear_enhance_total"] = sum(enhances.values())
        character["gear_power"] = gear.gear_power(
            character.get("gear_rank", 1), enhances
        )
        return character

    def _ensure_gear_rows_sync(self, character_id: int) -> None:
        """강화 행이 없는 부위를 0단계로 채운다(캐릭터를 만들 때 한 번만)."""
        self.conn.executemany(
            "INSERT OR IGNORE INTO character_gear (character_id, slot) VALUES (?, ?)",
            [(character_id, slot) for slot in range(1, gear.GEAR_SLOT_COUNT + 1)],
        )

    def _gear_rows_sync(self, character_id: int) -> dict[int, int]:
        """캐릭터의 부위별 강화 단계. 저장 행이 없는 부위는 0으로 본다.

        조회할 때마다 행을 만들면 읽기 경로가 쓰기를 하게 되므로,
        기본값은 여기서 채우고 저장은 캐릭터 생성·강화에서만 한다.
        """
        enhances = {slot: 0 for slot in range(1, gear.GEAR_SLOT_COUNT + 1)}
        for row in self.conn.execute(
            "SELECT slot, enhance FROM character_gear WHERE character_id = ?",
            (character_id,),
        ):
            enhances[row["slot"]] = row["enhance"]
        return enhances

    def _ensure_character(
        self, user_id: int, user: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """대표 사도를 돌려준다. 이미 읽은 user 행이 있으면 다시 조회하지 않는다."""
        if user is None:
            user = self._ensure_user(user_id)
        active_id = user.get("active_character_id")
        if active_id:
            row = self.conn.execute(
                "SELECT * FROM characters WHERE id = ? AND user_id = ?", (active_id, user_id)
            ).fetchone()
            if row is not None:
                return self._attach_gear(dict(row))

        row = self.conn.execute(
            "SELECT * FROM characters WHERE user_id = ? ORDER BY id LIMIT 1", (user_id,)
        ).fetchone()
        if row is None:
            cursor = self.conn.execute(
                "INSERT INTO characters (user_id, name) VALUES (?, ?)", (user_id, "트릭컬")
            )
            self._ensure_gear_rows_sync(cursor.lastrowid)
            row = self.conn.execute(
                "SELECT * FROM characters WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        self.conn.execute(
            "UPDATE users SET active_character_id = ? WHERE user_id = ?", (row["id"], user_id)
        )
        # 대표 사도가 바뀌면 순위도 달라진다.
        self._ranking_cache = None
        return self._attach_gear(dict(row))

    def _ledger(self, user_id: int, kind: str, currency: str, amount: int, detail: str = "") -> None:
        self.conn.execute(
            "INSERT INTO transactions (user_id, kind, currency, amount, detail) VALUES (?, ?, ?, ?, ?)",
            (user_id, kind, currency, amount, detail),
        )

    def _spend_in_tx(self, user: dict[str, Any], costs: dict[str, int], kind: str, detail: str) -> None:
        """트랜잭션 안에서 재화를 차감하고 원장에 남긴다."""
        for currency, amount in costs.items():
            if user[currency] < amount:
                raise InsufficientFunds(currency, amount, user[currency])
        for currency, amount in costs.items():
            self.conn.execute(
                f"UPDATE users SET {currency} = {currency} - ? WHERE user_id = ?",
                (amount, user["user_id"]),
            )
            self._ledger(user["user_id"], kind, currency, -amount, detail)

    def _grant_in_tx(self, user_id: int, rewards: dict[str, int], kind: str, detail: str) -> None:
        for currency, amount in rewards.items():
            if currency not in economy.CURRENCIES or amount <= 0:
                continue
            self.conn.execute(
                f"UPDATE users SET {currency} = {currency} + ? WHERE user_id = ?",
                (amount, user_id),
            )
            self._ledger(user_id, kind, currency, amount, detail)

    def _record_admin(self, actor_id: int, action: str, target_id: int | None, detail: str) -> None:
        self.conn.execute(
            "INSERT INTO admin_actions (actor_id, action, target_id, detail) VALUES (?, ?, ?, ?)",
            (actor_id, action, target_id, detail),
        )

    def _tx_begin(self) -> None:
        # 어떤 쓰기든 순위 계산 결과를 바꿀 수 있으므로 캐시를 버린다.
        self._ranking_cache = None
        self.conn.execute("BEGIN IMMEDIATE")

    def _commit(self) -> None:
        self.conn.execute("COMMIT")

    def _rollback(self) -> None:
        try:
            self.conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass

    # ------------------------------------------------------------------ 유저·캐릭터

    async def get_profile(self, user_id: int) -> dict[str, Any]:
        return await self._run(self._get_profile_sync, user_id)

    async def get_user(self, user_id: int) -> dict[str, Any]:
        return await self._run(self._ensure_user, user_id)

    async def list_characters(self, user_id: int) -> list[dict[str, Any]]:
        return await self._run(self._list_characters_sync, user_id)

    async def set_active_character(self, user_id: int, character_id: int) -> dict[str, Any]:
        return await self._run(self._set_active_character_sync, user_id, character_id)

    def _get_profile_sync(self, user_id: int) -> dict[str, Any]:
        user = self._ensure_user(user_id)
        character = self._ensure_character(user_id, user)
        characters = [
            dict(row)
            for row in self.conn.execute(
                "SELECT * FROM characters WHERE user_id = ? ORDER BY id", (user_id,)
            )
        ]
        user["active_character_id"] = character["id"]
        board_power = self._board_state_sync(user_id)["power"]
        character = self._attach_gear(character)
        gear_power = character["gear_power"]
        plaza_power = self._plaza_power_sync(user_id)
        return {
            "user": user,
            "character": character,
            "characters": characters,
            "power": economy.combat_power(
                character["level"],
                character["skill_level"],
                board_power,
                gear_power,
                plaza_power,
            ),
            "board_power": board_power,
            "gear_power": gear_power,
            "plaza_power": plaza_power,
            "level_power": economy.level_power(character["level"]),
            "skill_power": economy.skill_power(character["skill_level"]),
            "bonus_pct": economy.board_bonus_pct(board_power),
            "combat_rank": self._combat_rank_for(user_id),
            "board_rank": self._board_rank_sync(user_id),
        }

    def _list_characters_sync(self, user_id: int) -> list[dict[str, Any]]:
        self._ensure_user(user_id)
        self._ensure_character(user_id)
        return [
            dict(row)
            for row in self.conn.execute(
                "SELECT * FROM characters WHERE user_id = ? ORDER BY id", (user_id,)
            )
        ]

    async def update_apostle(
        self,
        user_id: int,
        *,
        name: str | None = None,
        role_class: str | None = None,
        aside_name: str | None = None,
        personality: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        return await self._run(
            self._update_apostle_sync, user_id, name, role_class, aside_name, personality
        )

    def _update_apostle_sync(
        self,
        user_id: int,
        name: str | None,
        role_class: str | None,
        aside_name: str | None,
        personality: str | None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """유저 한 명의 사도 설정을 바꾼다. 넘기지 않은 값은 유지한다."""
        character = self._ensure_character(user_id)
        updates: dict[str, Any] = {}

        if name is not None:
            name = name.strip()
            if not name or len(name) > 20:
                raise ValueError("사도 이름은 1~20자여야 해요.")
            updates["name"] = name
        if aside_name is not None:
            aside_name = aside_name.strip()
            if len(aside_name) > 20:
                raise ValueError("어사이드 이름은 20자까지 정할 수 있어요.")
            updates["aside_name"] = aside_name
        if role_class is not None:
            if role_class not in economy.CHARACTER_CLASSES:
                raise ValueError(
                    "역할군은 " + ", ".join(economy.CHARACTER_CLASSES) + " 중에서 골라 주세요."
                )
            updates["role_class"] = role_class
        if personality is not None:
            if personality not in economy.CHARACTER_PERSONALITIES:
                raise ValueError(
                    "성격은 " + ", ".join(economy.CHARACTER_PERSONALITIES) + " 중에서 골라 주세요."
                )
            updates["personality"] = personality

        if updates:
            assignments = ", ".join(f"{key} = ?" for key in updates)
            self.conn.execute(
                f"UPDATE characters SET {assignments} WHERE id = ?",
                (*updates.values(), character["id"]),
            )
            # 순위표에 실리는 이름·역할군이 바뀌었다.
            self._ranking_cache = None
        return self._fetch_character(character["id"]), self._fetch_user(user_id)

    def _set_active_character_sync(self, user_id: int, character_id: int) -> dict[str, Any]:
        self._ensure_user(user_id)
        row = self.conn.execute(
            "SELECT * FROM characters WHERE id = ? AND user_id = ?", (character_id, user_id)
        ).fetchone()
        if row is None:
            raise UnknownItem(character_id)
        self.conn.execute(
            "UPDATE users SET active_character_id = ? WHERE user_id = ?", (character_id, user_id)
        )
        # 대표 사도가 바뀌면 순위도 달라진다.
        self._ranking_cache = None
        return dict(row)

    # ------------------------------------------------------------------ 재화·경험치

    async def add_currency(
        self,
        user_id: int,
        currency: str,
        amount: int,
        kind: str = "grant",
        detail: str = "",
    ) -> dict[str, Any]:
        return await self._run(self._add_currency_sync, user_id, currency, amount, kind, detail)

    async def record_admin(
        self, actor_id: int, action: str, target_id: int | None = None, detail: str = ""
    ) -> None:
        await self._run(self._record_admin, actor_id, action, target_id, detail)

    async def revoke_currency(
        self, user_id: int, currency: str, amount: int, actor_id: int, detail: str = ""
    ) -> dict[str, Any]:
        return await self._run(
            self._revoke_currency_sync, user_id, currency, amount, actor_id, detail
        )

    async def add_xp(
        self, user_id: int, amount: int, quest_key: str | None = None
    ) -> tuple[dict[str, Any], int, dict[str, int]]:
        return await self._run(self._add_xp_sync, user_id, amount, quest_key)

    async def bump_quest(self, user_id: int, quest_key: str, amount: int = 1) -> None:
        await self._run(self._bump_quest_sync, user_id, quest_key, amount)

    def _add_currency_sync(
        self, user_id: int, currency: str, amount: int, kind: str, detail: str
    ) -> dict[str, Any]:
        if currency not in economy.CURRENCIES:
            raise ValueError(f"unknown currency: {currency}")
        if amount < 0:
            raise ValueError("amount must be non-negative")
        self._ensure_user(user_id)
        self._tx_begin()
        try:
            self._grant_in_tx(user_id, {currency: amount}, kind, detail)
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return self._fetch_user(user_id)

    def _revoke_currency_sync(
        self, user_id: int, currency: str, amount: int, actor_id: int, detail: str
    ) -> dict[str, Any]:
        if currency not in economy.CURRENCIES:
            raise ValueError(f"unknown currency: {currency}")
        if amount <= 0:
            raise ValueError("amount must be positive")
        self._ensure_user(user_id)
        self._tx_begin()
        try:
            user = self._fetch_user(user_id)
            if user[currency] < amount:
                raise InsufficientFunds(currency, amount, user[currency])
            self.conn.execute(
                f"UPDATE users SET {currency} = {currency} - ? WHERE user_id = ?",
                (amount, user_id),
            )
            self._ledger(user_id, "revoke", currency, -amount, detail)
            self._record_admin(actor_id, "revoke", user_id, f"{currency} {amount} {detail}".strip())
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return self._fetch_user(user_id)

    def _add_xp_sync(
        self, user_id: int, amount: int, quest_key: str | None = None
    ) -> tuple[dict[str, Any], int, dict[str, int]]:
        if amount < 0:
            raise ValueError("amount must be non-negative")
        user = self._ensure_user(user_id)
        character = self._ensure_character(user_id, user)
        amount = economy.apply_skill_bonus(amount, character["skill_level"])
        self._tx_begin()
        try:
            progress, rewards = self._apply_xp_in_tx(
                user_id, character, amount, "level up"
            )
            self._commit()
        except BaseException:
            self._rollback()
            raise
        # 채팅 경험치와 대화 퀘스트는 한 번의 호출로 처리해 DB 왕복을 줄인다.
        if quest_key:
            self._bump_quest_sync(user_id, quest_key)
        return self._fetch_character(character["id"]), progress.levels_gained, rewards

    def _apply_xp_in_tx(
        self,
        user_id: int,
        character: dict[str, Any],
        amount: int,
        detail: str,
    ) -> tuple[economy.Progress, dict[str, int]]:
        """트랜잭션 안에서 경험치를 적용하고 레벨업 보상을 지급한다."""
        progress = economy.apply_xp(
            character["level"], character["xp"], character["star"], amount
        )
        self.conn.execute(
            "UPDATE characters SET level = ?, xp = ? WHERE id = ?",
            (progress.level, progress.xp, character["id"]),
        )
        rewards = economy.level_up_rewards_between(
            character["level"], progress.level
        )
        if rewards:
            self._grant_in_tx(
                user_id,
                rewards,
                "level_up",
                f"Lv.{character['level']}->{progress.level} {detail}".strip(),
            )
        return progress, rewards

    def _bump_quest_sync(self, user_id: int, quest_key: str, amount: int = 1) -> None:
        if quest_key not in economy.QUEST_BY_KEY:
            return
        day = economy.day_key()
        self._ensure_user(user_id)
        self.conn.execute(
            "INSERT INTO quest_progress (user_id, day, quest_key, progress) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(user_id, day, quest_key) DO UPDATE SET progress = progress + ?",
            (user_id, day, quest_key, amount, amount),
        )

    async def level_up_skill(
        self, user_id: int, unlimited: bool = False
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        return await self._run(self._level_up_skill_sync, user_id, unlimited)

    def _level_up_skill_sync(
        self, user_id: int, unlimited: bool
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        self._ensure_user(user_id)
        character = self._ensure_character(user_id)
        self._tx_begin()
        try:
            character = self._fetch_character(character["id"])
            if character["skill_level"] >= economy.MAX_SKILL_LEVEL:
                raise MaxSkillLevelReached
            cap = economy.skill_level_cap(character["aside_level"])
            if character["skill_level"] >= cap:
                raise SkillLevelCapped(
                    cap, economy.skill_required_aside(cap + 1)
                )
            cost = economy.skill_cost(character["skill_level"])
            if not unlimited:
                user = self._fetch_user(user_id)
                self._spend_in_tx(
                    user,
                    cost,
                    "skill",
                    f"skill {character['skill_level']}->{character['skill_level'] + 1}",
                )
            self.conn.execute(
                "UPDATE characters SET skill_level = skill_level + 1 WHERE id = ?",
                (character["id"],),
            )
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return self._fetch_character(character["id"]), self._fetch_user(user_id)

    # ------------------------------------------------------------------ 사도 장비

    async def gear_state(
        self, user_id: int, level_gate: bool = True
    ) -> dict[str, Any]:
        return await self._run(self._gear_state_sync, user_id, level_gate)

    def _gear_state_sync(
        self, user_id: int, level_gate: bool = True
    ) -> dict[str, Any]:
        return self._gear_state_for(self._ensure_character(user_id), level_gate)

    def _gear_state_for(
        self, character: dict[str, Any], level_gate: bool = True
    ) -> dict[str, Any]:
        """캐릭터의 장비 6부위 상태와 비용을 계산한다."""
        rank = int(character.get("gear_rank", 1))
        enhances = character.get("gear_enhance") or self._gear_rows_sync(character["id"])
        slots: list[dict[str, Any]] = []
        for slot in range(1, gear.GEAR_SLOT_COUNT + 1):
            enhance = int(enhances.get(slot, 0))
            slots.append(
                {
                    "slot": slot,
                    "name": gear.slot_label(rank, slot),
                    "type": gear.slot_type_name(rank, slot),
                    "enhance": enhance,
                    "power": gear.slot_power(rank, slot, enhance),
                    "next_cost": (
                        economy.gear_enhance_cost(rank, enhance)
                        if enhance < economy.MAX_GEAR_ENHANCE
                        else None
                    ),
                }
            )
        return {
            "character": character,
            "rank": rank,
            "max_rank": economy.MAX_GEAR_RANK,
            "max_enhance": economy.MAX_GEAR_ENHANCE,
            "level": int(character.get("level", 1)),
            "slots": slots,
            "power": gear.gear_power(rank, enhances),
            "refund": economy.gear_refund_total(rank, list(enhances.values())),
            "next_rank_level": (
                economy.gear_rank_level_required(rank) if level_gate else 0
            ),
            "next_rank_cost": (
                economy.gear_rank_up_cost(rank)
                if rank < economy.MAX_GEAR_RANK
                else None
            ),
        }

    async def enhance_gear(
        self, user_id: int, slot: int, unlimited: bool = False
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, int]]:
        return await self._run(self._enhance_gear_sync, user_id, slot, unlimited)

    def _enhance_gear_sync(
        self, user_id: int, slot: int, unlimited: bool
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, int]]:
        if not 1 <= slot <= gear.GEAR_SLOT_COUNT:
            raise ValueError(f"invalid gear slot: {slot}")
        character = self._ensure_character(user_id)
        self._tx_begin()
        try:
            enhances = self._gear_rows_sync(character["id"])
            current = int(enhances.get(slot, 0))
            if current >= economy.MAX_GEAR_ENHANCE:
                raise MaxGearEnhanceReached
            cost = economy.gear_enhance_cost(
                int(character.get("gear_rank", 1)), current
            )
            if not unlimited:
                user = self._fetch_user(user_id)
                self._spend_in_tx(
                    user,
                    cost,
                    "gear_enhance",
                    f"slot {slot} +{current}->+{current + 1}",
                )
            # 강화 행이 없는 예전 캐릭터도 한 번에 처리되도록 upsert 로 쓴다.
            self.conn.execute(
                "INSERT INTO character_gear (character_id, slot, enhance) "
                "VALUES (?, ?, 1) "
                "ON CONFLICT(character_id, slot) DO UPDATE SET enhance = enhance + 1",
                (character["id"], slot),
            )
            self._bump_quest_sync(user_id, "gear_enhance")
            self._commit()
        except BaseException:
            self._rollback()
            raise
        state = self._gear_state_sync(user_id)
        part = next(item for item in state["slots"] if item["slot"] == slot)
        return state, part, cost

    async def upgrade_gear(
        self, user_id: int, unlimited: bool = False, level_gate: bool = True
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, int], dict[str, int]]:
        return await self._run(
            self._upgrade_gear_sync, user_id, unlimited, level_gate
        )

    def _upgrade_gear_sync(
        self, user_id: int, unlimited: bool, level_gate: bool = True
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, int], dict[str, int]]:
        """6부위를 다음 랭크로 한 번에 올린다. 강화는 초기화된다."""
        character = self._ensure_character(user_id)
        self._tx_begin()
        try:
            rank = int(character.get("gear_rank", 1))
            if rank >= economy.MAX_GEAR_RANK:
                raise MaxGearRankReached
            required = economy.gear_rank_level_required(rank)
            level = int(character.get("level", 1))
            if level_gate and level < required:
                raise GearLevelTooLow(required, level)
            cost = economy.gear_rank_up_cost(rank)
            enhances = self._gear_rows_sync(character["id"])
            refund = economy.gear_refund_total(rank, list(enhances.values()))
            if not unlimited:
                user = self._fetch_user(user_id)
                self._spend_in_tx(
                    user, cost, "gear_rank_up", f"gear rank {rank}->{rank + 1}"
                )
                self._grant_in_tx(
                    user_id, refund, "gear_rank_up", "6부위 강화 초기화 반환"
                )
            self.conn.execute(
                "UPDATE characters SET gear_rank = gear_rank + 1 WHERE id = ?",
                (character["id"],),
            )
            self.conn.execute(
                "UPDATE character_gear SET enhance = 0 WHERE character_id = ?",
                (character["id"],),
            )
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return (
            self._fetch_character(character["id"]),
            self._fetch_user(user_id),
            cost,
            refund if not unlimited else {"refine_stone": 0},
        )

    # ------------------------------------------------------------------ 성장 명령

    async def breakthrough(
        self, user_id: int, unlimited: bool = False
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        return await self._run(self._breakthrough_sync, user_id, unlimited)

    async def level_up_aside(
        self, user_id: int, unlimited: bool = False
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        return await self._run(self._level_up_aside_sync, user_id, unlimited)

    def _breakthrough_sync(
        self, user_id: int, unlimited: bool
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        self._ensure_user(user_id)
        character = self._ensure_character(user_id)
        self._tx_begin()
        try:
            character = self._fetch_character(character["id"])
            cost = economy.breakthrough_cost(character["star"])
            if character["star"] >= economy.MAX_STAR or cost is None:
                raise MaxStarReached
            if not unlimited:
                user = self._fetch_user(user_id)
                self._spend_in_tx(
                    user, cost, "breakthrough", f"star {character['star']}->{character['star'] + 1}"
                )
            self.conn.execute(
                "UPDATE characters SET star = star + 1 WHERE id = ?", (character["id"],)
            )
            self._bump_quest_sync(user_id, "breakthrough")
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return self._fetch_character(character["id"]), self._fetch_user(user_id)

    def _level_up_aside_sync(
        self, user_id: int, unlimited: bool
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        self._ensure_user(user_id)
        character = self._ensure_character(user_id)
        self._tx_begin()
        try:
            character = self._fetch_character(character["id"])
            if character["star"] < economy.ASIDE_UNLOCK_STAR:
                raise AsideLocked(economy.ASIDE_UNLOCK_STAR)
            if character["aside_level"] >= economy.MAX_ASIDE_LEVEL:
                raise MaxAsideLevelReached
            cost = economy.aside_cost(character["aside_level"])
            if not unlimited:
                user = self._fetch_user(user_id)
                if user["shukaron"] < cost:
                    raise InsufficientFunds("shukaron", cost, user["shukaron"])
                self.conn.execute(
                    "UPDATE users SET shukaron = shukaron - ? WHERE user_id = ?",
                    (cost, user_id),
                )
                self._ledger(
                    user_id,
                    "aside",
                    "shukaron",
                    -cost,
                    f"aside {character['aside_level']}->{character['aside_level'] + 1}",
                )
            self.conn.execute(
                "UPDATE characters SET aside_level = aside_level + 1 WHERE id = ?",
                (character["id"],),
            )
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return self._fetch_character(character["id"]), self._fetch_user(user_id)

    # ------------------------------------------------------------------ 송금

    async def transfer(
        self,
        sender_id: int,
        receiver_id: int,
        currency: str,
        amount: int,
        unlimited: bool = False,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        return await self._run(
            self._transfer_sync, sender_id, receiver_id, currency, amount, unlimited
        )

    def _transfer_sync(
        self,
        sender_id: int,
        receiver_id: int,
        currency: str,
        amount: int,
        unlimited: bool,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if currency not in economy.CURRENCIES:
            raise ValueError(f"unknown currency: {currency}")
        if amount <= 0:
            raise ValueError("amount must be positive")
        if sender_id == receiver_id:
            raise InvalidTransfer("sender and receiver are the same user")

        self._ensure_user(sender_id)
        self._ensure_user(receiver_id)
        self._ensure_character(sender_id)
        self._ensure_character(receiver_id)
        self._tx_begin()
        try:
            sender = self._fetch_user(sender_id)
            if not unlimited:
                if sender[currency] < amount:
                    raise InsufficientFunds(currency, amount, sender[currency])
                self.conn.execute(
                    f"UPDATE users SET {currency} = {currency} - ? WHERE user_id = ?",
                    (amount, sender_id),
                )
                self._ledger(sender_id, "transfer_out", currency, -amount, f"to {receiver_id}")
            self.conn.execute(
                f"UPDATE users SET {currency} = {currency} + ? WHERE user_id = ?",
                (amount, receiver_id),
            )
            self._ledger(receiver_id, "transfer_in", currency, amount, f"from {sender_id}")
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return self._fetch_user(sender_id), self._fetch_user(receiver_id)

    # ------------------------------------------------------------------ 상점·인벤토리

    async def list_items(
        self, include_disabled: bool = False, shop: str | None = "general"
    ) -> list[dict[str, Any]]:
        return await self._run(self._list_items_sync, include_disabled, shop)

    async def purchase(
        self,
        user_id: int,
        item_id: int,
        unlimited: bool = False,
        shop: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any], int]:
        return await self._run(self._purchase_sync, user_id, item_id, unlimited, shop)

    async def inventory(self, user_id: int) -> list[dict[str, Any]]:
        return await self._run(self._inventory_sync, user_id)

    async def use_item(
        self, user_id: int, item_id: int
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], str | None]:
        return await self._run(self._use_item_sync, user_id, item_id)

    async def history(self, user_id: int, limit: int = 10) -> list[dict[str, Any]]:
        return await self._run(self._history_sync, user_id, limit)

    def _list_items_sync(
        self, include_disabled: bool, shop: str | None
    ) -> list[dict[str, Any]]:
        conditions: list[str] = []
        params: list[Any] = []
        if not include_disabled:
            conditions.append("enabled = 1")
        if shop is not None:
            conditions.append("shop = ?")
            params.append(shop)
        query = "SELECT * FROM shop_items"
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY id"
        return [dict(row) for row in self.conn.execute(query, params)]

    def _purchase_sync(
        self, user_id: int, item_id: int, unlimited: bool, shop: str | None
    ) -> tuple[dict[str, Any], dict[str, Any], int]:
        item_row = self.conn.execute(
            "SELECT * FROM shop_items WHERE id = ?", (item_id,)
        ).fetchone()
        if item_row is None:
            raise UnknownItem(item_id)
        item = dict(item_row)
        if shop is not None and item["shop"] != shop:
            raise UnknownItem(item_id)

        self._ensure_user(user_id)
        self._tx_begin()
        try:
            now = int(time.time())
            if not item["enabled"]:
                raise UnknownItem(item_id)
            if item["available_until"] is not None and item["available_until"] < now:
                raise ShopUnavailable
            if item["stock"] is not None and item["stock"] <= 0:
                raise OutOfStock

            bought_row = self.conn.execute(
                "SELECT count FROM purchase_counts WHERE user_id = ? AND item_id = ?",
                (user_id, item_id),
            ).fetchone()
            bought = bought_row["count"] if bought_row else 0
            if item["per_user_limit"] is not None and bought >= item["per_user_limit"]:
                raise ShopLimitReached

            if not unlimited:
                user = self._fetch_user(user_id)
                self._spend_in_tx(
                    user,
                    {item["price_currency"]: item["price_amount"]},
                    "purchase",
                    item["name"],
                )
            if item["stock"] is not None:
                self.conn.execute(
                    "UPDATE shop_items SET stock = stock - 1 WHERE id = ?", (item_id,)
                )
            self.conn.execute(
                "INSERT INTO inventory (user_id, item_id, quantity) VALUES (?, ?, 1) "
                "ON CONFLICT(user_id, item_id) DO UPDATE SET quantity = quantity + 1",
                (user_id, item_id),
            )
            self.conn.execute(
                "INSERT INTO purchase_counts (user_id, item_id, count) VALUES (?, ?, 1) "
                "ON CONFLICT(user_id, item_id) DO UPDATE SET count = count + 1",
                (user_id, item_id),
            )
            self._bump_quest_sync(user_id, "purchase")
            self._commit()
        except BaseException:
            self._rollback()
            raise

        owned = self.conn.execute(
            "SELECT quantity FROM inventory WHERE user_id = ? AND item_id = ?",
            (user_id, item_id),
        ).fetchone()
        return item, self._fetch_user(user_id), owned["quantity"] if owned else 0

    def _inventory_sync(self, user_id: int) -> list[dict[str, Any]]:
        self._ensure_user(user_id)
        rows = self.conn.execute(
            "SELECT s.*, i.quantity FROM inventory i JOIN shop_items s ON s.id = i.item_id "
            "WHERE i.user_id = ? AND i.quantity > 0 ORDER BY s.id",
            (user_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def _use_item_sync(
        self, user_id: int, item_id: int
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        self._ensure_user(user_id)
        character = self._ensure_character(user_id)
        rolled: str | None = None
        self._tx_begin()
        try:
            item_row = self.conn.execute(
                "SELECT * FROM shop_items WHERE id = ?", (item_id,)
            ).fetchone()
            if item_row is None:
                raise UnknownItem(item_id)
            item = dict(item_row)

            owned = self.conn.execute(
                "SELECT quantity FROM inventory WHERE user_id = ? AND item_id = ?",
                (user_id, item_id),
            ).fetchone()
            if owned is None or owned["quantity"] <= 0:
                raise UnknownItem(item_id)

            self.conn.execute(
                "UPDATE inventory SET quantity = quantity - 1 WHERE user_id = ? AND item_id = ?",
                (user_id, item_id),
            )
            if item["reward_kind"] == "currency":
                currency = item["reward_currency"]
                if currency not in economy.CURRENCIES:
                    raise ValueError(f"unknown reward currency: {currency}")
                self._grant_in_tx(
                    user_id, {currency: item["reward_amount"]}, "item_use", item["name"]
                )
            elif item["reward_kind"] == "dish":
                dish = random.choice(economy.DISHES)
                self.conn.execute(
                    "INSERT INTO dishes (user_id, dish_key, quantity) VALUES (?, ?, 1) "
                    "ON CONFLICT(user_id, dish_key) DO UPDATE SET quantity = quantity + 1",
                    (user_id, dish.key),
                )
                rolled = dish.key
            elif item["reward_kind"] == "xp":
                self._apply_xp_in_tx(
                    user_id, character, item["reward_amount"], item["name"]
                )
            else:
                raise ValueError(f"unknown reward kind: {item['reward_kind']}")
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return (
            item,
            self._fetch_character(character["id"]),
            self._fetch_user(user_id),
            rolled,
        )

    def _history_sync(self, user_id: int, limit: int) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM transactions WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, max(1, min(limit, 25))),
        ).fetchall()
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------ 퀘스트·출석

    async def quests(self, user_id: int) -> list[dict[str, Any]]:
        return await self._run(self._quests_sync, user_id)

    async def claim_quest(
        self, user_id: int, quest_key: str
    ) -> tuple[Any, dict[str, Any]]:
        return await self._run(self._claim_quest_sync, user_id, quest_key)

    async def claim_attendance(
        self, user_id: int
    ) -> tuple[dict[str, Any], dict[str, int], int]:
        return await self._run(self._claim_attendance_sync, user_id)

    def _quests_sync(self, user_id: int) -> list[dict[str, Any]]:
        day = economy.day_key()
        self._ensure_user(user_id)
        progress_rows = {
            row["quest_key"]: row["progress"]
            for row in self.conn.execute(
                "SELECT quest_key, progress FROM quest_progress WHERE user_id = ? AND day = ?",
                (user_id, day),
            )
        }
        claimed = {
            row["quest_key"]
            for row in self.conn.execute(
                "SELECT quest_key FROM quest_claims WHERE user_id = ? AND day = ?",
                (user_id, day),
            )
        }
        result = []
        for quest in economy.QUEST_TEMPLATES:
            result.append(
                {
                    "key": quest.key,
                    "title": quest.title,
                    "goal": quest.goal,
                    "rewards": quest.rewards,
                    "progress": min(progress_rows.get(quest.key, 0), quest.goal),
                    "claimed": quest.key in claimed,
                }
            )
        return result

    def _claim_quest_sync(
        self, user_id: int, quest_key: str
    ) -> tuple[Any, dict[str, Any]]:
        quest = economy.QUEST_BY_KEY.get(quest_key)
        if quest is None:
            raise ValueError(f"unknown quest: {quest_key}")
        day = economy.day_key()
        self._ensure_user(user_id)
        self._ensure_character(user_id)
        self._tx_begin()
        try:
            if self.conn.execute(
                "SELECT 1 FROM quest_claims WHERE user_id = ? AND day = ? AND quest_key = ?",
                (user_id, day, quest_key),
            ).fetchone():
                raise QuestAlreadyClaimed
            row = self.conn.execute(
                "SELECT progress FROM quest_progress WHERE user_id = ? AND day = ? AND quest_key = ?",
                (user_id, day, quest_key),
            ).fetchone()
            progress = row["progress"] if row else 0
            if progress < quest.goal:
                raise QuestNotCompleted(progress, quest.goal)
            self.conn.execute(
                "INSERT INTO quest_claims (user_id, day, quest_key) VALUES (?, ?, ?)",
                (user_id, day, quest_key),
            )
            self._grant_in_tx(user_id, quest.rewards, "quest", quest.title)
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return quest, self._fetch_user(user_id)

    def _claim_attendance_sync(
        self, user_id: int
    ) -> tuple[dict[str, Any], dict[str, int], int]:
        today = economy.day_key()
        yesterday = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
        self._ensure_user(user_id)
        self._ensure_character(user_id)
        self._tx_begin()
        try:
            if self.conn.execute(
                "SELECT 1 FROM attendance WHERE user_id = ? AND day = ?", (user_id, today)
            ).fetchone():
                raise AttendanceAlreadyClaimed
            previous = self.conn.execute(
                "SELECT streak FROM attendance WHERE user_id = ? AND day = ?",
                (user_id, yesterday),
            ).fetchone()
            streak = (previous["streak"] + 1) if previous else 1
            rewards = economy.attendance_rewards(streak)
            self.conn.execute(
                "INSERT INTO attendance (user_id, day, streak) VALUES (?, ?, ?)",
                (user_id, today, streak),
            )
            self._grant_in_tx(user_id, rewards, "attendance", f"streak {streak}")
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return self._fetch_user(user_id), rewards, streak

    # ------------------------------------------------------------------ 운영 기능

    async def add_item(self, actor_id: int, **fields: Any) -> dict[str, Any]:
        return await self._run(self._add_item_sync, actor_id, fields)

    async def disable_item(self, item_id: int, actor_id: int) -> dict[str, Any]:
        return await self._run(self._disable_item_sync, item_id, actor_id)

    async def grant_item(
        self, user_id: int, item_id: int, quantity: int, actor_id: int
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        return await self._run(self._grant_item_sync, user_id, item_id, quantity, actor_id)

    async def audit_log(self, limit: int = 15) -> list[dict[str, Any]]:
        return await self._run(self._audit_log_sync, limit)

    async def current_season(self) -> dict[str, Any]:
        return await self._run(self._current_season_sync)

    async def leaderboard(self, limit: int = 10) -> list[dict[str, Any]]:
        return await self._run(self._leaderboard_sync, limit)

    async def combat_leaderboard(self, limit: int = 10) -> list[dict[str, Any]]:
        return await self._run(self._combat_leaderboard_sync, limit)

    async def combat_rank(self, user_id: int) -> dict[str, Any]:
        return await self._run(self._combat_rank_sync, user_id)

    async def leaderboard_channels(self) -> list[dict[str, Any]]:
        return await self._run(self._leaderboard_channels_sync)

    def _leaderboard_channels_sync(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT guild_id, leaderboard_channel_id, leaderboard_message_id "
            "FROM guild_settings WHERE leaderboard_channel_id IS NOT NULL"
        ).fetchall()
        return [dict(row) for row in rows]

    async def active_characters(self) -> list[dict[str, Any]]:
        return await self._run(self._active_characters_sync)

    def _active_characters_sync(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT u.user_id, c.name, c.star FROM users u "
            "JOIN characters c ON c.id = u.active_character_id"
        ).fetchall()
        return [dict(row) for row in rows]

    async def close_season(self, actor_id: int) -> dict[str, Any]:
        return await self._run(self._close_season_sync, actor_id)

    async def get_guild_settings(self, guild_id: int) -> dict[str, Any]:
        return await self._run(self._get_guild_settings_sync, guild_id)

    async def update_guild_settings(self, guild_id: int, **fields: Any) -> dict[str, Any]:
        return await self._run(self._update_guild_settings_sync, guild_id, fields)

    async def get_dungeon_channels(self, guild_id: int) -> list[dict[str, Any]]:
        return await self._run(self._get_dungeon_channels_sync, guild_id)

    def _get_dungeon_channels_sync(self, guild_id: int) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT channel_id, dungeon_key FROM dungeon_channels WHERE guild_id = ?",
            (guild_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    async def set_dungeon_channel(
        self, guild_id: int, channel_id: int, dungeon_key: str
    ) -> None:
        await self._run(self._set_dungeon_channel_sync, guild_id, channel_id, dungeon_key)

    def _set_dungeon_channel_sync(
        self, guild_id: int, channel_id: int, dungeon_key: str
    ) -> None:
        if dungeon_key not in economy.DUNGEON_BY_KEY:
            raise ValueError(f"unknown dungeon: {dungeon_key}")
        self.conn.execute(
            "INSERT INTO dungeon_channels (guild_id, channel_id, dungeon_key) "
            "VALUES (?, ?, ?) ON CONFLICT(guild_id, channel_id) "
            "DO UPDATE SET dungeon_key = excluded.dungeon_key",
            (guild_id, channel_id, dungeon_key),
        )
        self.conn.commit()

    async def remove_dungeon_channel(self, guild_id: int, channel_id: int) -> None:
        await self._run(self._remove_dungeon_channel_sync, guild_id, channel_id)

    def _remove_dungeon_channel_sync(self, guild_id: int, channel_id: int) -> None:
        self.conn.execute(
            "DELETE FROM dungeon_channels WHERE guild_id = ? AND channel_id = ?",
            (guild_id, channel_id),
        )
        self.conn.commit()

    async def claim_dungeon_entry(self, user_id: int, guild_id: int) -> bool:
        return await self._run(self._claim_dungeon_entry_sync, user_id, guild_id)

    def _claim_dungeon_entry_sync(self, user_id: int, guild_id: int) -> bool:
        now = int(time.time())
        row = self.conn.execute(
            "SELECT last_at FROM dungeon_entries WHERE user_id = ? AND guild_id = ?",
            (user_id, guild_id),
        ).fetchone()
        if row is not None and now - row["last_at"] < economy.DUNGEON_ENTRY_COOLDOWN_SECONDS:
            return False
        self.conn.execute(
            "INSERT INTO dungeon_entries (user_id, guild_id, last_at) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id, guild_id) DO UPDATE SET last_at = excluded.last_at",
            (user_id, guild_id, now),
        )
        self.conn.commit()
        return True

    # ------------------------------------------------------------------ 연회장

    async def dish_stock(self, user_id: int) -> dict[str, int]:
        return await self._run(self._dish_stock_sync, user_id)

    def _dish_stock_sync(self, user_id: int) -> dict[str, int]:
        rows = self.conn.execute(
            "SELECT dish_key, quantity FROM dishes WHERE user_id = ? AND quantity > 0",
            (user_id,),
        ).fetchall()
        return {row["dish_key"]: row["quantity"] for row in rows}

    async def cook(
        self, user_id: int, dish_key: str, unlimited: bool = False
    ) -> tuple[dict[str, int], dict[str, Any]]:
        return await self._run(self._cook_sync, user_id, dish_key, unlimited)

    def _cook_sync(
        self, user_id: int, dish_key: str, unlimited: bool
    ) -> tuple[dict[str, int], dict[str, Any]]:
        dish = economy.DISH_BY_KEY.get(dish_key)
        if dish is None:
            raise ValueError(f"unknown dish: {dish_key}")

        self._ensure_user(user_id)
        self._tx_begin()
        try:
            if not unlimited:
                user = self._fetch_user(user_id)
                self._spend_in_tx(user, dish.costs, "cook", dish.name)
            self.conn.execute(
                "INSERT INTO dishes (user_id, dish_key, quantity) VALUES (?, ?, 1) "
                "ON CONFLICT(user_id, dish_key) DO UPDATE SET quantity = quantity + 1",
                (user_id, dish.key),
            )
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return self._dish_stock_sync(user_id), self._fetch_user(user_id)

    async def serve_dish(
        self, user_id: int, dish_key: str
    ) -> tuple[dict[str, Any], dict[str, int], int]:
        return await self._run(self._serve_dish_sync, user_id, dish_key)

    def _serve_dish_sync(
        self, user_id: int, dish_key: str
    ) -> tuple[dict[str, Any], dict[str, int], int]:
        dish = economy.DISH_BY_KEY.get(dish_key)
        if dish is None:
            raise ValueError(f"unknown dish: {dish_key}")

        self._ensure_user(user_id)
        self._tx_begin()
        try:
            stock = self.conn.execute(
                "SELECT quantity FROM dishes WHERE user_id = ? AND dish_key = ?",
                (user_id, dish.key),
            ).fetchone()
            if stock is None or stock["quantity"] <= 0:
                raise DishMissing

            if stock["quantity"] > 1:
                self.conn.execute(
                    "UPDATE dishes SET quantity = quantity - 1 WHERE user_id = ? AND dish_key = ?",
                    (user_id, dish.key),
                )
            else:
                self.conn.execute(
                    "DELETE FROM dishes WHERE user_id = ? AND dish_key = ?",
                    (user_id, dish.key),
                )

            user = self._fetch_user(user_id)
            before = economy.affinity_level(user["affinity"])
            points = min(user["affinity"] + dish.affinity, economy.AFFINITY_MAX)
            self.conn.execute(
                "UPDATE users SET affinity = ? WHERE user_id = ?", (points, user_id)
            )
            after = economy.affinity_level(points)

            rewards: dict[str, int] = {}
            for level in range(before + 1, after + 1):
                for currency, amount in economy.affinity_reward(level).items():
                    rewards[currency] = rewards.get(currency, 0) + amount
            if rewards:
                self._grant_in_tx(user_id, rewards, "affinity", f"Lv.{after}")
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return self._fetch_user(user_id), rewards, after - before

    # ------------------------------------------------------------------ 정원

    async def garden_plots(self, user_id: int) -> list[dict[str, Any]]:
        return await self._run(self._garden_plots_sync, user_id)

    def _garden_plots_sync(self, user_id: int) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM garden_plots WHERE user_id = ? ORDER BY slot", (user_id,)
        ).fetchall()
        return [dict(row) for row in rows]

    async def plant_crop(self, user_id: int, crop_key: str) -> dict[str, Any]:
        return await self._run(self._plant_crop_sync, user_id, crop_key)

    def _plant_crop_sync(self, user_id: int, crop_key: str) -> dict[str, Any]:
        crop = economy.GARDEN_BY_KEY.get(crop_key)
        if crop is None:
            raise ValueError(f"unknown crop: {crop_key}")

        self._ensure_user(user_id)
        self._tx_begin()
        try:
            used = {
                row["slot"]
                for row in self.conn.execute(
                    "SELECT slot FROM garden_plots WHERE user_id = ?", (user_id,)
                )
            }
            slot = next(
                (number for number in range(1, economy.GARDEN_SLOTS + 1) if number not in used),
                None,
            )
            if slot is None:
                raise GardenFull

            user = self._fetch_user(user_id)
            self._spend_in_tx(user, {"gold": crop.seed_cost}, "garden_plant", crop.name)
            planted_at = int(time.time())
            self.conn.execute(
                "INSERT INTO garden_plots (user_id, slot, crop_key, planted_at) "
                "VALUES (?, ?, ?, ?)",
                (user_id, slot, crop.key, planted_at),
            )
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return {"slot": slot, "crop_key": crop.key, "planted_at": planted_at}

    async def harvest_garden(
        self, user_id: int, rng: Callable[[], float] | None = None
    ) -> list[dict[str, Any]]:
        return await self._run(self._harvest_garden_sync, user_id, rng or random.random)

    def _harvest_garden_sync(
        self, user_id: int, rng: Callable[[], float]
    ) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM garden_plots WHERE user_id = ? ORDER BY slot", (user_id,)
        ).fetchall()
        if not rows:
            return []

        now = int(time.time())
        harvested: list[dict[str, Any]] = []
        self._ensure_user(user_id)
        power = self._board_power_sync(user_id)
        bonus = economy.board_bonus_pct(power)
        self._tx_begin()
        try:
            for row in rows:
                crop = economy.GARDEN_BY_KEY.get(row["crop_key"])
                if crop is None:
                    self.conn.execute(
                        "DELETE FROM garden_plots WHERE user_id = ? AND slot = ?",
                        (user_id, row["slot"]),
                    )
                    continue
                if not economy.crop_is_ready(crop, row["planted_at"], now):
                    continue
                base, lucky = economy.crop_harvest(crop, rng())
                amount = economy.apply_board_bonus(base, power)
                self.conn.execute(
                    "DELETE FROM garden_plots WHERE user_id = ? AND slot = ?",
                    (user_id, row["slot"]),
                )
                self._grant_in_tx(user_id, {crop.currency: amount}, "garden_harvest", crop.name)
                harvested.append(
                    {
                        "slot": row["slot"],
                        "crop_key": crop.key,
                        "currency": crop.currency,
                        "amount": amount,
                        "base": base,
                        "bonus": bonus,
                        "lucky": lucky,
                    }
                )
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return harvested

    # ------------------------------------------------------------------ 사도 보드

    async def board_state(self, user_id: int) -> dict[str, Any]:
        return await self._run(self._board_state_sync, user_id)

    def _board_state_sync(self, user_id: int) -> dict[str, Any]:
        character = self._ensure_character(user_id)
        # 관문 행은 관문을 열 때만 만든다(읽기 경로에서 쓰지 않도록).
        row = self.conn.execute(
            "SELECT gate FROM board_gates WHERE character_id = ?", (character["id"],)
        ).fetchone()
        gate = row["gate"] if row is not None else 1
        paints = self._board_paint_map_sync(user_id).get(user_id, {})
        own = paints.get(character["id"], set())
        nodes = economy.board_nodes(gate)
        next_node = next((node for node in nodes if node.key not in own), None)
        stats = economy.board_totals(own, _shared_paints(paints, character["id"]))
        next_gate = gate + 1 if gate < economy.BOARD_MAX_GATE else None
        return {
            "character": character,
            "gate": gate,
            "own": own,
            "gate_painted": sum(1 for node in nodes if node.key in own),
            "gate_total": len(nodes),
            "next": next_node,
            "next_cost": economy.board_node_cost(next_node) if next_node else None,
            "gate_complete": next_node is None,
            "next_gate_star": economy.BOARD_GATE_STAR.get(next_gate) if next_gate else None,
            "next_gate_cost": (
                dict(economy.BOARD_GATE_COSTS[next_gate]) if next_gate else None
            ),
            "stats": stats,
            "power": economy.board_power(stats),
            "max_gate": economy.BOARD_MAX_GATE,
        }

    def _board_paint_map_sync(
        self, user_id: int | None = None
    ) -> dict[int, dict[int, set[str]]]:
        """유저 -> 사도 -> 칠한 칸. user_id 를 주면 그 유저만 모은다."""
        sql = (
            "SELECT characters.user_id, paints.character_id, paints.node_key "
            "FROM board_paints AS paints "
            "JOIN characters ON characters.id = paints.character_id"
        )
        params: tuple[Any, ...] = ()
        if user_id is not None:
            sql += " WHERE characters.user_id = ?"
            params = (user_id,)
        paints: dict[int, dict[int, set[str]]] = {}
        for row in self.conn.execute(sql, params):
            paints.setdefault(row["user_id"], {}).setdefault(row["character_id"], set()).add(
                row["node_key"]
            )
        return paints

    async def board_power(self, user_id: int) -> int:
        return await self._run(self._board_power_sync, user_id)

    def _board_power_sync(self, user_id: int) -> int:
        return self._board_state_sync(user_id)["power"]

    async def board_ranking(self, limit: int = 10) -> list[dict[str, Any]]:
        return await self._run(self._board_ranking_sync, max(1, min(limit, 25)))

    def _board_ranking_sync(self, limit: int) -> list[dict[str, Any]]:
        # 캐시에 든 dict 를 그대로 넘기면 호출자가 고칠 수 있어 복사해서 준다.
        return [dict(row) for row in self._board_scores_sync()[:limit]]

    async def board_rank(self, user_id: int) -> dict[str, Any]:
        return await self._run(self._board_rank_sync, user_id)

    def _board_rank_sync(self, user_id: int) -> dict[str, Any]:
        rankings = self._rankings_sync()
        index = rankings.board_ranks.get(user_id)
        if index is None:
            return {"rank": None, "total": len(rankings.board), "power": 0}
        return {
            "rank": index,
            "total": len(rankings.board),
            "power": rankings.board[index - 1]["power"],
        }

    def _rankings_sync(self) -> _Rankings:
        """전투력·보드 순위. 계산 결과는 쓰기가 시작될 때 무효화된다."""
        if self._ranking_cache is None:
            self._ranking_cache = self._compute_rankings_sync()
        return self._ranking_cache

    def _compute_rankings_sync(self) -> _Rankings:
        """두 순위를 한 번의 스캔으로 함께 계산한다.

        전투력도 보드 순위도 결국 모든 대표 사도의 보드·장비 전투력을 필요로 해서,
        예전처럼 두 번 훑지 않고 한 번에 계산한다.
        """
        users = self.conn.execute(
            "SELECT u.user_id, c.id AS character_id, c.name, c.level, c.star, "
            "c.skill_level, c.gear_rank FROM users u "
            "JOIN characters c ON c.id = u.active_character_id"
        ).fetchall()
        paints = self._board_paint_map_sync()
        gates = {
            row["character_id"]: row["gate"]
            for row in self.conn.execute("SELECT character_id, gate FROM board_gates")
        }
        gear_map: dict[int, dict[int, int]] = {}
        for row in self.conn.execute(
            "SELECT character_id, slot, enhance FROM character_gear"
        ):
            gear_map.setdefault(row["character_id"], {})[row["slot"]] = row["enhance"]
        plaza_levels: dict[int, dict[str, int]] = {}
        for row in self.conn.execute("SELECT user_id, stat_key, level FROM plaza_stats"):
            plaza_levels.setdefault(row["user_id"], {})[row["stat_key"]] = row["level"]
        shining = {
            row["user_id"]: row["stat_key"]
            for row in self.conn.execute("SELECT user_id, stat_key FROM plaza_shining")
        }

        combat: list[dict[str, Any]] = []
        board: list[dict[str, Any]] = []
        for user in users:
            own_map = paints.get(user["user_id"], {})
            own = own_map.get(user["character_id"], set())
            totals = economy.board_totals(
                own, _shared_paints(own_map, user["character_id"])
            )
            board_power = economy.board_power(totals)
            gear_power = gear.gear_power(
                user["gear_rank"], gear_map.get(user["character_id"], {})
            )
            plaza_power = economy.plaza_total(
                plaza_levels.get(user["user_id"], {}), shining.get(user["user_id"])
            )
            combat.append(
                {
                    "user_id": user["user_id"],
                    "name": user["name"],
                    "level": user["level"],
                    "star": user["star"],
                    "skill_level": user["skill_level"],
                    "gear_rank": user["gear_rank"],
                    "board_power": board_power,
                    "gear_power": gear_power,
                    "plaza_power": plaza_power,
                    "power": economy.combat_power(
                        user["level"],
                        user["skill_level"],
                        board_power,
                        gear_power,
                        plaza_power,
                    ),
                }
            )
            # 보드 순위는 실제로 칸을 칠한 유저만 센다.
            if own:
                board.append(
                    {
                        "user_id": user["user_id"],
                        "name": user["name"],
                        "power": board_power,
                        "gate": gates.get(user["character_id"], 1),
                        "painted": len(own),
                    }
                )
        combat.sort(key=lambda row: (-row["power"], row["user_id"]))
        board.sort(key=lambda row: (-row["power"], row["user_id"]))
        # 유저별 순위를 색인해 두면 요청마다 전체를 훑지 않아도 된다.
        return _Rankings(
            combat,
            board,
            {row["user_id"]: index for index, row in enumerate(combat, start=1)},
            {row["user_id"]: index for index, row in enumerate(board, start=1)},
        )

    def _board_scores_sync(self) -> list[dict[str, Any]]:
        """대표 사도의 보드 전투력으로 유저 순위를 매긴다."""
        return self._rankings_sync().board

    async def paint_board(
        self, user_id: int, unlimited: bool = False
    ) -> tuple[dict[str, Any], economy.BoardNode]:
        return await self._run(self._paint_board_sync, user_id, unlimited)

    def _paint_board_sync(
        self, user_id: int, unlimited: bool
    ) -> tuple[dict[str, Any], economy.BoardNode]:
        state = self._board_state_sync(user_id)
        node = state["next"]
        if node is None:
            raise BoardComplete
        cost = economy.board_node_cost(node)
        self._tx_begin()
        try:
            if not unlimited:
                user = self._fetch_user(user_id)
                self._spend_in_tx(
                    user, {economy.BOARD_CURRENCY: cost}, "board_paint", node.key
                )
            self.conn.execute(
                "INSERT OR IGNORE INTO board_paints (character_id, node_key, painted_at) "
                "VALUES (?, ?, ?)",
                (state["character"]["id"], node.key, int(time.time())),
            )
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return self._board_state_sync(user_id), node

    async def open_board_gate(
        self, user_id: int, unlimited: bool = False
    ) -> tuple[dict[str, Any], int, dict[str, int]]:
        return await self._run(self._open_board_gate_sync, user_id, unlimited)

    def _open_board_gate_sync(
        self, user_id: int, unlimited: bool
    ) -> tuple[dict[str, Any], int, dict[str, int]]:
        state = self._board_state_sync(user_id)
        gate = state["gate"]
        if gate >= economy.BOARD_MAX_GATE and state["gate_complete"]:
            raise BoardComplete
        if not state["gate_complete"]:
            raise BoardGateLocked
        required_star = economy.BOARD_GATE_STAR[gate + 1]
        if int(state["character"]["star"]) < required_star:
            raise BoardGateStarLocked(required_star, int(state["character"]["star"]))
        cost = dict(economy.BOARD_GATE_COSTS[gate + 1])
        self._tx_begin()
        try:
            if not unlimited:
                user = self._fetch_user(user_id)
                self._spend_in_tx(user, cost, "board_gate", f"{gate + 1}관문")
            self.conn.execute(
                "INSERT INTO board_gates (character_id, gate) VALUES (?, ?) "
                "ON CONFLICT(character_id) DO UPDATE SET gate = ?",
                (state["character"]["id"], gate + 1, gate + 1),
            )
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return self._board_state_sync(user_id), gate + 1, cost

    # ------------------------------------------------------------------ 모여라 사도

    async def plaza_state(self, user_id: int) -> dict[str, Any]:
        return await self._run(self._plaza_state_sync, user_id)

    def _plaza_levels_sync(self, user_id: int) -> dict[str, int]:
        """스탯별 광장 레벨. 저장 행이 없는 스탯은 0으로 본다."""
        levels = {stat.key: 0 for stat in economy.PLAZA_STATS}
        for row in self.conn.execute(
            "SELECT stat_key, level FROM plaza_stats WHERE user_id = ?", (user_id,)
        ):
            if row["stat_key"] in levels:
                levels[row["stat_key"]] = row["level"]
        return levels

    def _plaza_shining_sync(self, user_id: int) -> str | None:
        row = self.conn.execute(
            "SELECT stat_key FROM plaza_shining WHERE user_id = ?", (user_id,)
        ).fetchone()
        return row["stat_key"] if row is not None else None

    def _plaza_power_sync(self, user_id: int) -> int:
        return economy.plaza_total(
            self._plaza_levels_sync(user_id), self._plaza_shining_sync(user_id)
        )

    def _plaza_state_sync(self, user_id: int) -> dict[str, Any]:
        self._ensure_user(user_id)
        levels = self._plaza_levels_sync(user_id)
        shining = self._plaza_shining_sync(user_id)
        tracks: list[dict[str, Any]] = []
        for stat in economy.PLAZA_STATS:
            level = levels.get(stat.key, 0)
            tracks.append(
                {
                    "key": stat.key,
                    "name": stat.name,
                    "level": level,
                    "max_level": economy.PLAZA_MAX_LEVEL,
                    "bonus": economy.plaza_bonus(
                        stat.key, level, shining == stat.key
                    ),
                    "shining": shining == stat.key,
                    "next_cost": (
                        {economy.PLAZA_CURRENCY: economy.plaza_level_cost(level)}
                        if level < economy.PLAZA_MAX_LEVEL
                        else None
                    ),
                }
            )
        return {
            "tracks": tracks,
            "shining": shining,
            "shine_cost": {economy.PLAZA_WHISTLE: economy.PLAZA_SHINE_WHISTLE_COST},
            "power": economy.plaza_total(levels, shining),
            "max_level": economy.PLAZA_MAX_LEVEL,
        }

    async def plaza_level_up(
        self, user_id: int, stat_key: str, unlimited: bool = False
    ) -> tuple[dict[str, Any], dict[str, int]]:
        return await self._run(
            self._plaza_level_up_sync, user_id, stat_key, unlimited
        )

    def _plaza_level_up_sync(
        self, user_id: int, stat_key: str, unlimited: bool
    ) -> tuple[dict[str, Any], dict[str, int]]:
        """빛을 써서 광장 스탯 레벨을 1 올린다."""
        if stat_key not in economy.PLAZA_BY_KEY:
            raise ValueError(f"unknown plaza stat: {stat_key}")
        self._ensure_user(user_id)
        level = self._plaza_levels_sync(user_id).get(stat_key, 0)
        if level >= economy.PLAZA_MAX_LEVEL:
            raise PlazaMaxLevelReached
        cost = {economy.PLAZA_CURRENCY: economy.plaza_level_cost(level)}
        self._tx_begin()
        try:
            if not unlimited:
                user = self._fetch_user(user_id)
                self._spend_in_tx(
                    user, cost, "plaza", f"{stat_key} Lv.{level}->{level + 1}"
                )
            self.conn.execute(
                "INSERT INTO plaza_stats (user_id, stat_key, level) VALUES (?, ?, 1) "
                "ON CONFLICT(user_id, stat_key) DO UPDATE SET level = level + 1",
                (user_id, stat_key),
            )
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return self._plaza_state_sync(user_id), cost

    async def plaza_shine(
        self, user_id: int, stat_key: str, unlimited: bool = False
    ) -> tuple[dict[str, Any], dict[str, int]]:
        return await self._run(self._plaza_shine_sync, user_id, stat_key, unlimited)

    def _plaza_shine_sync(
        self, user_id: int, stat_key: str, unlimited: bool
    ) -> tuple[dict[str, Any], dict[str, int]]:
        """호루라기로 빛나라 사도(스탯 보너스 2배)를 지정한다."""
        if stat_key not in economy.PLAZA_BY_KEY:
            raise ValueError(f"unknown plaza stat: {stat_key}")
        self._ensure_user(user_id)
        if self._plaza_shining_sync(user_id) == stat_key:
            raise PlazaAlreadyShining
        cost = {economy.PLAZA_WHISTLE: economy.PLAZA_SHINE_WHISTLE_COST}
        self._tx_begin()
        try:
            if not unlimited:
                user = self._fetch_user(user_id)
                self._spend_in_tx(user, cost, "plaza_shine", stat_key)
            self.conn.execute(
                "INSERT INTO plaza_shining (user_id, stat_key) VALUES (?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET stat_key = excluded.stat_key",
                (user_id, stat_key),
            )
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return self._plaza_state_sync(user_id), cost

    async def backup(self, directory: str, keep: int) -> str:
        return await self._run(self._backup_sync, directory, keep)

    def _add_item_sync(self, actor_id: int, fields: dict[str, Any]) -> dict[str, Any]:
        name = str(fields["name"]).strip()
        price_currency = str(fields["price_currency"])
        reward_kind = str(fields["reward_kind"])
        reward_currency = fields.get("reward_currency")
        if not name or len(name) > 40:
            raise ValueError("아이템 이름은 1~40자여야 해요.")
        if price_currency not in economy.CURRENCIES:
            raise ValueError(f"unknown currency: {price_currency}")
        if int(fields["price_amount"]) <= 0 or int(fields["reward_amount"]) <= 0:
            raise ValueError("가격과 보상 수량은 1 이상이어야 해요.")
        if reward_kind == "currency" and reward_currency not in economy.CURRENCIES:
            raise ValueError(f"unknown currency: {reward_currency}")
        if reward_kind not in {"currency", "xp"}:
            raise ValueError(f"unknown reward kind: {reward_kind}")

        duration_hours = fields.get("duration_hours")
        available_until = int(time.time()) + int(duration_hours) * 3600 if duration_hours else None
        try:
            cursor = self.conn.execute(
                "INSERT INTO shop_items "
                "(name, description, price_currency, price_amount, reward_kind, "
                " reward_currency, reward_amount, stock, per_user_limit, available_until) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    name,
                    str(fields.get("description", "")).strip(),
                    price_currency,
                    int(fields["price_amount"]),
                    reward_kind,
                    reward_currency if reward_kind == "currency" else None,
                    int(fields["reward_amount"]),
                    fields.get("stock"),
                    fields.get("per_user_limit"),
                    available_until,
                ),
            )
        except sqlite3.IntegrityError as error:
            raise ValueError("같은 이름의 아이템이 이미 있어요.") from error

        self._record_admin(actor_id, "item_add", None, name)
        row = self.conn.execute(
            "SELECT * FROM shop_items WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return dict(row)

    def _disable_item_sync(self, item_id: int, actor_id: int) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM shop_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise UnknownItem(item_id)
        self.conn.execute("UPDATE shop_items SET enabled = 0 WHERE id = ?", (item_id,))
        self.conn.commit()
        self._record_admin(actor_id, "item_disable", None, row["name"])
        updated = self.conn.execute(
            "SELECT * FROM shop_items WHERE id = ?", (item_id,)
        ).fetchone()
        return dict(updated)

    def _grant_item_sync(
        self, user_id: int, item_id: int, quantity: int, actor_id: int
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if not 1 <= quantity <= 100:
            raise ValueError("수량은 1~100 사이여야 해요.")
        item_row = self.conn.execute("SELECT * FROM shop_items WHERE id = ?", (item_id,)).fetchone()
        if item_row is None:
            raise UnknownItem(item_id)
        self._ensure_user(user_id)
        self._tx_begin()
        try:
            self.conn.execute(
                "INSERT INTO inventory (user_id, item_id, quantity) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id, item_id) DO UPDATE SET quantity = quantity + ?",
                (user_id, item_id, quantity, quantity),
            )
            self._ledger(user_id, "admin_item", "item", quantity, item_row["name"])
            self._record_admin(actor_id, "item_grant", user_id, f"{item_row['name']} x{quantity}")
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return dict(item_row), self._fetch_user(user_id)

    def _audit_log_sync(self, limit: int) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM admin_actions ORDER BY id DESC LIMIT ?", (max(1, min(limit, 30)),)
        ).fetchall()
        return [dict(row) for row in rows]

    def _current_season_sync(self) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM seasons WHERE ended_at IS NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if row is None:
            number = self.conn.execute("SELECT COALESCE(MAX(number), 0) + 1 AS n FROM seasons").fetchone()["n"]
            cursor = self.conn.execute("INSERT INTO seasons (number) VALUES (?)", (number,))
            row = self.conn.execute("SELECT * FROM seasons WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return dict(row)

    def _combat_scores_sync(self) -> list[dict[str, Any]]:
        """모든 유저의 종합 전투력을 계산해 높은 순으로 돌려준다."""
        return self._rankings_sync().combat

    def _combat_leaderboard_sync(self, limit: int) -> list[dict[str, Any]]:
        scores = self._combat_scores_sync()[: max(1, min(limit, 25))]
        result: list[dict[str, Any]] = []
        for rank, row in enumerate(scores, start=1):
            entry = dict(row)
            entry["rank"] = rank
            result.append(entry)
        return result

    def _combat_rank_sync(self, user_id: int) -> dict[str, Any]:
        self._ensure_user(user_id)
        self._ensure_character(user_id)
        return self._combat_rank_for(user_id)

    def _combat_rank_for(self, user_id: int) -> dict[str, Any]:
        """이미 유저·사도 행이 있는 상태에서 전투력 순위만 찾는다."""
        rankings = self._rankings_sync()
        index = rankings.combat_ranks.get(user_id)
        if index is None:
            return {"rank": None, "total": len(rankings.combat), "power": 0}
        return {
            "rank": index,
            "total": len(rankings.combat),
            "power": rankings.combat[index - 1]["power"],
        }

    def _leaderboard_sync(self, limit: int) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT c.user_id, c.name, c.level, c.xp, c.star, c.aside_level FROM characters c "
            "ORDER BY c.level DESC, c.xp DESC, c.id ASC LIMIT ?",
            (max(1, min(limit, 25)),),
        ).fetchall()
        return [dict(row) for row in rows]

    def _close_season_sync(self, actor_id: int) -> dict[str, Any]:
        self._tx_begin()
        try:
            season = self._current_season_sync()
            top = self._leaderboard_sync(10)
            for rank, row in enumerate(top, start=1):
                self.conn.execute(
                    "INSERT INTO season_results (season_id, rank, user_id, name, level, star) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (season["id"], rank, row["user_id"], row["name"], row["level"], row["star"]),
                )
            for rank, rewards in economy.SEASON_REWARDS.items():
                if rank <= len(top):
                    self._grant_in_tx(
                        top[rank - 1]["user_id"], rewards, "season", f"rank {rank}"
                    )
            self.conn.execute("UPDATE seasons SET ended_at = unixepoch() WHERE id = ?", (season["id"],))
            self.conn.execute("UPDATE characters SET level = 1, xp = 0")
            new_number = season["number"] + 1
            self.conn.execute("INSERT INTO seasons (number) VALUES (?)", (new_number,))
            self._record_admin(actor_id, "season_close", None, f"{season['number']} -> {new_number}")
            self._commit()
        except BaseException:
            self._rollback()
            raise
        return {"season": season, "results": top, "new_number": new_number}

    def _get_guild_settings_sync(self, guild_id: int) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM guild_settings WHERE guild_id = ?", (guild_id,)
        ).fetchone()
        if row is None:
            return {
                "guild_id": guild_id,
                "announce_channel_id": None,
                "xp_cooldown": None,
                "levelup_announce": None,
                "welcome_channel_id": None,
                "leave_channel_id": None,
                "welcome_message": None,
                "leave_message": None,
                "onboarding_enabled": 1,
                "leaderboard_channel_id": None,
                "leaderboard_message_id": None,
            }
        result = dict(row)
        for key in (
            "welcome_channel_id",
            "leave_channel_id",
            "welcome_message",
            "leave_message",
            "leaderboard_channel_id",
            "leaderboard_message_id",
        ):
            result.setdefault(key, None)
        result.setdefault("onboarding_enabled", 1)
        return result

    def _update_guild_settings_sync(self, guild_id: int, fields: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "announce_channel_id", "xp_cooldown", "levelup_announce",
            "welcome_channel_id", "leave_channel_id", "welcome_message", "leave_message",
            "onboarding_enabled", "leaderboard_channel_id", "leaderboard_message_id",
        }
        updates = {key: value for key, value in fields.items() if key in allowed}
        if not updates:
            return self._get_guild_settings_sync(guild_id)

        self._ensure_guild_settings(guild_id)
        assignments = ", ".join(f"{key} = ?" for key in updates)
        self.conn.execute(
            f"UPDATE guild_settings SET {assignments} WHERE guild_id = ?",
            (*updates.values(), guild_id),
        )
        return self._get_guild_settings_sync(guild_id)

    def _ensure_guild_settings(self, guild_id: int) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO guild_settings (guild_id) VALUES (?)",
            (guild_id,),
        )

    async def get_guild_role_mappings(self, guild_id: int) -> dict[tuple[str, str], int]:
        return await self._run(self._get_guild_role_mappings_sync, guild_id)

    def _get_guild_role_mappings_sync(self, guild_id: int) -> dict[tuple[str, str], int]:
        rows = self.conn.execute(
            "SELECT kind, key, role_id FROM guild_role_mappings WHERE guild_id = ?",
            (guild_id,),
        ).fetchall()
        return {(row["kind"], row["key"]): row["role_id"] for row in rows}

    async def set_guild_role_mapping(
        self, guild_id: int, kind: str, key: str, role_id: int
    ) -> None:
        await self._run(self._set_guild_role_mapping_sync, guild_id, kind, key, role_id)

    def _set_guild_role_mapping_sync(
        self, guild_id: int, kind: str, key: str, role_id: int
    ) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO guild_role_mappings (guild_id, kind, key, role_id) "
            "VALUES (?, ?, ?, ?)",
            (guild_id, kind, key, role_id),
        )

    async def remove_guild_role_mapping(
        self, guild_id: int, kind: str, key: str
    ) -> None:
        await self._run(self._remove_guild_role_mapping_sync, guild_id, kind, key)

    def _remove_guild_role_mapping_sync(
        self, guild_id: int, kind: str, key: str
    ) -> None:
        self.conn.execute(
            "DELETE FROM guild_role_mappings WHERE guild_id = ? AND kind = ? AND key = ?",
            (guild_id, kind, key),
        )

    def _backup_sync(self, directory: str, keep: int) -> str:
        target_dir = Path(directory).expanduser()
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"trickcal-{time.strftime('%Y%m%d-%H%M%S')}.db"
        destination = sqlite3.connect(target)
        try:
            self.conn.backup(destination)
        finally:
            destination.close()

        backups = sorted(
            target_dir.glob("trickcal-*.db"), key=lambda path: path.stat().st_mtime, reverse=True
        )
        for stale in backups[max(keep, 1):]:
            stale.unlink(missing_ok=True)
        return str(target)
