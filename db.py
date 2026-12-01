"""SQLite 저장소.

sqlite3 는 동기 API 이므로 asyncio.to_thread + 락으로 감싸 이벤트 루프를 막지 않는다.
재화 차감처럼 검증과 갱신이 함께 있어야 하는 작업은 트랜잭션(BEGIN IMMEDIATE) 안에서 처리한다.
"""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path
from typing import Any, Callable

import economy

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id     INTEGER PRIMARY KEY,
    gold        INTEGER NOT NULL DEFAULT 1000,
    crayon      INTEGER NOT NULL DEFAULT 100,
    eleif       INTEGER NOT NULL DEFAULT 0,
    macaron     INTEGER NOT NULL DEFAULT 0,
    shukaron    INTEGER NOT NULL DEFAULT 0,
    level       INTEGER NOT NULL DEFAULT 1,
    xp          INTEGER NOT NULL DEFAULT 0,
    star        INTEGER NOT NULL DEFAULT 1,
    aside_level INTEGER NOT NULL DEFAULT 1,
    created_at  INTEGER NOT NULL DEFAULT (unixepoch())
);

CREATE TABLE IF NOT EXISTS shop_items (
    id              INTEGER PRIMARY KEY,
    name            TEXT NOT NULL UNIQUE,
    description     TEXT NOT NULL DEFAULT '',
    price_currency  TEXT NOT NULL,
    price_amount    INTEGER NOT NULL,
    reward_kind     TEXT NOT NULL,             -- 'currency' | 'xp'
    reward_currency TEXT,                      -- reward_kind 가 'currency' 일 때만 사용
    reward_amount   INTEGER NOT NULL,
    enabled         INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS inventory (
    user_id  INTEGER NOT NULL,
    item_id  INTEGER NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, item_id)
);
"""

# (name, description, price_currency, price_amount, reward_kind, reward_currency, reward_amount)
SHOP_SEED: list[tuple[str, str, str, int, str, str | None, int]] = [
    ("모카롱 한 봉지", "달콤한 모카롱 50개", "gold", 300, "currency", "macaron", 50),
    ("크레용 세트", "돌파에 쓰이는 크레용 40개", "gold", 500, "currency", "crayon", 40),
    ("슈카롱 결정", "어사이드 레벨업 재료 슈카롱 20개", "gold", 800, "currency", "shukaron", 20),
    ("경험치 물약", "경험치 300을 즉시 획득", "gold", 400, "xp", None, 300),
    ("엘리프 교환권", "모카롱으로 엘리프 1개 교환", "macaron", 200, "currency", "eleif", 1),
    ("모카롱 특별 세트", "엘리프로 사는 모카롱 200개", "eleif", 2, "currency", "macaron", 200),
    ("크레용 대용량", "엘리프로 사는 크레용 300개", "eleif", 3, "currency", "crayon", 300),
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


class MaxStarReached(Exception):
    """이미 5성일 때."""


class MaxAsideLevelReached(Exception):
    """어사이드 최대 레벨일 때."""


class InvalidTransfer(Exception):
    """송금할 수 없는 요청일 때."""


class Database:
    def __init__(self, path: str | Path) -> None:
        self._path = str(path)
        self._conn: sqlite3.Connection | None = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------ 수명주기

    async def connect(self) -> None:
        await asyncio.to_thread(self._connect_sync)

    async def close(self) -> None:
        async with self._lock:
            await asyncio.to_thread(self._close_sync)

    def _connect_sync(self) -> None:
        if self._path != ":memory:":
            Path(self._path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._path, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA)
        self._conn = conn
        self._seed_items()

    def _close_sync(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("database is not connected")
        return self._conn

    # ------------------------------------------------------------------ 조회

    async def get_user(self, user_id: int) -> dict[str, Any]:
        return await self._run(self._get_user_sync, user_id)

    async def list_items(self) -> list[dict[str, Any]]:
        return await self._run(self._list_items_sync)

    # ------------------------------------------------------------------ 쓰기

    async def add_currency(self, user_id: int, currency: str, amount: int) -> dict[str, Any]:
        """재화를 더한다 (지급 명령)."""
        return await self._run(self._add_currency_sync, user_id, currency, amount)

    async def add_xp(self, user_id: int, amount: int) -> tuple[dict[str, Any], int]:
        """경험치를 더하고 자동 레벨업을 적용한다. (갱신된 유저, 오른 레벨 수)"""
        return await self._run(self._add_xp_sync, user_id, amount)

    async def breakthrough(self, user_id: int, unlimited: bool = False) -> dict[str, Any]:
        """크레용·골드를 내고 성급을 1 올린다. unlimited 면 무료."""
        return await self._run(self._breakthrough_sync, user_id, unlimited)

    async def level_up_aside(self, user_id: int, unlimited: bool = False) -> dict[str, Any]:
        """슈카롱을 내고 어사이드 레벨을 1 올린다. unlimited 면 무료."""
        return await self._run(self._level_up_aside_sync, user_id, unlimited)

    async def transfer(
        self,
        sender_id: int,
        receiver_id: int,
        currency: str,
        amount: int,
        unlimited: bool = False,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """한 유저의 재화를 다른 유저에게 옮긴다. (보낸 사람, 받은 사람)"""
        return await self._run(
            self._transfer_sync, sender_id, receiver_id, currency, amount, unlimited
        )

    async def purchase(
        self, user_id: int, item_id: int, unlimited: bool = False
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """아이템을 사고 보상을 지급한다. (아이템, 갱신된 유저) unlimited 면 무료."""
        return await self._run(self._purchase_sync, user_id, item_id, unlimited)

    # ------------------------------------------------------------------ 동기 구현

    async def _run(self, func: Callable[..., Any], *args: Any) -> Any:
        async with self._lock:
            return await asyncio.to_thread(func, *args)

    def _seed_items(self) -> None:
        self.conn.executemany(
            "INSERT INTO shop_items "
            "(name, description, price_currency, price_amount, reward_kind, reward_currency, reward_amount) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(name) DO NOTHING",
            SHOP_SEED,
        )

    def _ensure_user(self, user_id: int) -> None:
        if self._fetch_optional(user_id) is None:
            self.conn.execute(
                "INSERT OR IGNORE INTO users (user_id, gold, crayon) VALUES (?, ?, ?)",
                (
                    user_id,
                    economy.STARTING_BALANCE["gold"],
                    economy.STARTING_BALANCE["crayon"],
                ),
            )

    def _fetch_optional(self, user_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()

    def _fetch_user(self, user_id: int) -> dict[str, Any]:
        row = self._fetch_optional(user_id)
        if row is None:
            raise RuntimeError(f"user row missing: {user_id}")
        return dict(row)

    def _rollback(self) -> None:
        try:
            self.conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass

    def _get_user_sync(self, user_id: int) -> dict[str, Any]:
        self._ensure_user(user_id)
        return self._fetch_user(user_id)

    def _list_items_sync(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM shop_items WHERE enabled = 1 ORDER BY id").fetchall()
        return [dict(row) for row in rows]

    def _add_currency_sync(self, user_id: int, currency: str, amount: int) -> dict[str, Any]:
        if currency not in economy.CURRENCIES:
            raise ValueError(f"unknown currency: {currency}")
        if amount < 0:
            raise ValueError("amount must be non-negative")
        self._ensure_user(user_id)
        self.conn.execute(
            f"UPDATE users SET {currency} = {currency} + ? WHERE user_id = ?",
            (amount, user_id),
        )
        return self._fetch_user(user_id)

    def _add_xp_sync(self, user_id: int, amount: int) -> tuple[dict[str, Any], int]:
        if amount < 0:
            raise ValueError("amount must be non-negative")
        self._ensure_user(user_id)
        row = self._fetch_user(user_id)
        progress = economy.apply_xp(row["level"], row["xp"], row["star"], amount)
        self.conn.execute(
            "UPDATE users SET level = ?, xp = ? WHERE user_id = ?",
            (progress.level, progress.xp, user_id),
        )
        return self._fetch_user(user_id), progress.levels_gained

    def _breakthrough_sync(self, user_id: int, unlimited: bool = False) -> dict[str, Any]:
        self._ensure_user(user_id)
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            row = self._fetch_user(user_id)
            cost = economy.breakthrough_cost(row["star"])
            if row["star"] >= economy.MAX_STAR or cost is None:
                raise MaxStarReached
            if unlimited:
                self.conn.execute(
                    "UPDATE users SET star = star + 1 WHERE user_id = ?", (user_id,)
                )
            else:
                for currency, amount in cost.items():
                    if row[currency] < amount:
                        raise InsufficientFunds(currency, amount, row[currency])
                deductions = ", ".join(f"{currency} = {currency} - ?" for currency in cost)
                self.conn.execute(
                    f"UPDATE users SET {deductions}, star = star + 1 WHERE user_id = ?",
                    (*cost.values(), user_id),
                )
            self.conn.execute("COMMIT")
        except BaseException:
            self._rollback()
            raise
        return self._fetch_user(user_id)

    def _level_up_aside_sync(self, user_id: int, unlimited: bool = False) -> dict[str, Any]:
        self._ensure_user(user_id)
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            row = self._fetch_user(user_id)
            if row["aside_level"] >= economy.MAX_ASIDE_LEVEL:
                raise MaxAsideLevelReached
            cost = economy.aside_cost(row["aside_level"])
            if unlimited:
                self.conn.execute(
                    "UPDATE users SET aside_level = aside_level + 1 WHERE user_id = ?",
                    (user_id,),
                )
            else:
                if row["shukaron"] < cost:
                    raise InsufficientFunds("shukaron", cost, row["shukaron"])
                self.conn.execute(
                    "UPDATE users SET shukaron = shukaron - ?, aside_level = aside_level + 1 "
                    "WHERE user_id = ?",
                    (cost, user_id),
                )
            self.conn.execute("COMMIT")
        except BaseException:
            self._rollback()
            raise
        return self._fetch_user(user_id)

    def _purchase_sync(
        self, user_id: int, item_id: int, unlimited: bool = False
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        item_row = self.conn.execute(
            "SELECT * FROM shop_items WHERE id = ? AND enabled = 1", (item_id,)
        ).fetchone()
        if item_row is None:
            raise UnknownItem(item_id)
        item = dict(item_row)
        self._ensure_user(user_id)
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            row = self._fetch_user(user_id)
            price = item["price_amount"]
            currency = item["price_currency"]
            if not unlimited:
                if row[currency] < price:
                    raise InsufficientFunds(currency, price, row[currency])
                self.conn.execute(
                    f"UPDATE users SET {currency} = {currency} - ? WHERE user_id = ?",
                    (price, user_id),
                )

            if item["reward_kind"] == "currency":
                reward_currency = item["reward_currency"]
                if reward_currency not in economy.CURRENCIES:
                    raise ValueError(f"unknown reward currency: {reward_currency}")
                self.conn.execute(
                    f"UPDATE users SET {reward_currency} = {reward_currency} + ? WHERE user_id = ?",
                    (item["reward_amount"], user_id),
                )
            elif item["reward_kind"] == "xp":
                current = self._fetch_user(user_id)
                progress = economy.apply_xp(
                    current["level"], current["xp"], current["star"], item["reward_amount"]
                )
                self.conn.execute(
                    "UPDATE users SET level = ?, xp = ? WHERE user_id = ?",
                    (progress.level, progress.xp, user_id),
                )
            else:
                raise ValueError(f"unknown reward kind: {item['reward_kind']}")

            self.conn.execute(
                "INSERT INTO inventory (user_id, item_id, quantity) VALUES (?, ?, 1) "
                "ON CONFLICT(user_id, item_id) DO UPDATE SET quantity = quantity + 1",
                (user_id, item_id),
            )
            self.conn.execute("COMMIT")
        except BaseException:
            self._rollback()
            raise
        return item, self._fetch_user(user_id)

    def _transfer_sync(
        self,
        sender_id: int,
        receiver_id: int,
        currency: str,
        amount: int,
        unlimited: bool = False,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if currency not in economy.CURRENCIES:
            raise ValueError(f"unknown currency: {currency}")
        if amount <= 0:
            raise ValueError("amount must be positive")
        if sender_id == receiver_id:
            raise InvalidTransfer("sender and receiver are the same user")

        self._ensure_user(sender_id)
        self._ensure_user(receiver_id)
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            sender = self._fetch_user(sender_id)
            if not unlimited:
                if sender[currency] < amount:
                    raise InsufficientFunds(currency, amount, sender[currency])
                self.conn.execute(
                    f"UPDATE users SET {currency} = {currency} - ? WHERE user_id = ?",
                    (amount, sender_id),
                )
            self.conn.execute(
                f"UPDATE users SET {currency} = {currency} + ? WHERE user_id = ?",
                (amount, receiver_id),
            )
            self.conn.execute("COMMIT")
        except BaseException:
            self._rollback()
            raise
        return self._fetch_user(sender_id), self._fetch_user(receiver_id)
