"""트릭컬 장비 도감 데이터.

`resources/trickcal_gear.json`은 트릭컬 노트 장비 검색기의 공개 데이터에서
사도별 랭크 장비 6부위와 장비 이름·능력치를 추출한 정적 자료입니다.
게임 서버에 실시간으로 묻지 않으므로 응답이 빠르고 외부 장애에 영향을 받지 않습니다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Final

DEFAULT_PATH: Final[Path] = Path(__file__).resolve().parent / "resources" / "trickcal_gear.json"
MAX_RANK: Final[int] = 11


class GearCatalog:
    def __init__(self, raw: dict[str, Any]) -> None:
        self.source: str = raw.get("source", "")
        self.updated_at: str = raw.get("updated_at", "")
        self.slots: dict[str, str] = raw.get("slots", {})
        self.stat_names: dict[str, str] = raw.get("stat_names", {})
        self.items: list[dict[str, Any]] = raw.get("items", [])
        self.apostles: list[dict[str, Any]] = raw.get("apostles", [])

        self._items_by_ref: dict[str, dict[str, Any]] = {
            f"{item['slot']}:{item['id']}": item for item in self.items
        }
        self._users_by_ref: dict[str, list[str]] = {}
        for apostle in self.apostles:
            for row in apostle.get("ranks", []):
                for ref in row:
                    names = self._users_by_ref.setdefault(ref, [])
                    if apostle["name"] not in names:
                        names.append(apostle["name"])

    @classmethod
    def load(cls, path: str | Path | None = None) -> "GearCatalog":
        target = Path(path) if path is not None else DEFAULT_PATH
        with target.open(encoding="utf-8") as file:
            return cls(json.load(file))

    # ------------------------------------------------------------------ 사도

    def find_apostle(self, query: str) -> dict[str, Any] | None:
        needle = query.strip()
        if not needle:
            return None
        lowered = needle.lower()
        for apostle in self.apostles:
            if apostle["key"] == needle or apostle["name"] == needle:
                return apostle
        for apostle in self.apostles:
            if apostle["key"].lower() == lowered or apostle["name"].lower() == lowered:
                return apostle
        for apostle in self.apostles:
            if lowered in apostle["name"].lower() or lowered in apostle["key"].lower():
                return apostle
        return None

    def suggest_apostles(self, query: str, limit: int = 25) -> list[dict[str, Any]]:
        needle = query.strip().lower()
        return [
            apostle
            for apostle in self.apostles
            if not needle or needle in apostle["name"].lower() or needle in apostle["key"].lower()
        ][:limit]

    def rank_row(self, apostle: dict[str, Any], rank: int | None = None) -> tuple[int, list[str]]:
        rows = apostle.get("ranks", [])
        if rank is None:
            rank = len(rows)
        rank = max(1, min(int(rank), len(rows), MAX_RANK))
        row = rows[rank - 1] if rank <= len(rows) else []
        return rank, list(row)

    def item(self, ref: str) -> dict[str, Any] | None:
        return self._items_by_ref.get(ref)

    def slot_name(self, slot: str) -> str:
        return self.slots.get(slot, slot)

    # ------------------------------------------------------------------ 검색

    def search(
        self,
        query: str,
        *,
        rank: int | None = None,
        slot: str | None = None,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        needle = query.strip().lower()
        if not needle:
            return []
        matches = [
            item
            for item in self.items
            if needle in item["name"].lower()
            and (rank is None or item["rank"] == rank)
            and (slot is None or item["slot"] == slot)
        ]
        matches.sort(key=lambda item: (item["rank"], item["name"]))
        return matches[:limit]

    def suggest_items(self, query: str, limit: int = 25) -> list[dict[str, Any]]:
        needle = query.strip().lower()
        return [
            item
            for item in self.items
            if not needle or needle in item["name"].lower()
        ][:limit]

    def users_of(self, item: dict[str, Any]) -> list[str]:
        return self._users_by_ref.get(f"{item['slot']}:{item['id']}", [])

    def stats_text(self, item: dict[str, Any]) -> str:
        stats = item.get("stats") or {}
        if not stats:
            return "스탯 데이터 없음"
        return " · ".join(
            f"{self.stat_names.get(key, key)} +{value}" for key, value in stats.items()
        )
