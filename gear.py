"""트릭컬 장비 도감 데이터.

`resources/trickcal_gear.json`은 트릭컬 노트 장비 검색기의 공개 데이터에서
사도별 랭크 장비 6부위와 장비 이름·능력치를 추출한 정적 자료입니다.
게임 서버에 실시간으로 묻지 않으므로 응답이 빠르고 외부 장애에 영향을 받지 않습니다.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from statistics import mean
from typing import Any, Final

import economy

DEFAULT_PATH: Final[Path] = Path(__file__).resolve().parent / "resources" / "trickcal_gear.json"
# 실제 게임의 장비 최대 랭크. 값은 economy.MAX_GEAR_RANK 한 곳에서 관리하고
# 여기서는 도감 쪽 이름으로만 다시 노출한다. 공개 도감 데이터는 11랭까지라
# 12~13랭은 직전 랭크의 증가폭으로 이어 붙인 근사치를 쓴다.
MAX_RANK: Final[int] = economy.MAX_GEAR_RANK
# 사도 한 명은 장비를 6부위 착용한다.
GEAR_SLOT_COUNT: Final[int] = 6
# 강화 1단계마다 해당 부위 능력치가 오르는 비율(%).
ENHANCE_PCT_PER_LEVEL: Final[int] = 20
# 장비 능력치 합계가 보드·레벨보다 지나치게 커지지 않도록 나누는 값.
GEAR_POWER_DIVISOR: Final[int] = 4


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

        # 부위별 표준 능력치: 해당 랭크에서 사도 전체의 같은 자리 장비 평균.
        # 6부위 구성(무기·방어구·장신구)은 사도·랭크마다 달라서, 표시용 유형은
        # 그 자리에서 가장 많이 쓰인 유형을 따른다.
        self.slot_powers: dict[int, list[float]] = {}
        self.slot_types: dict[int, list[str]] = {}
        self.rank_powers: dict[int, int] = {}
        data_rank = max((len(apostle.get("ranks", [])) for apostle in self.apostles), default=0)
        for rank in range(1, min(MAX_RANK, data_rank) + 1):
            totals: list[list[int]] = [[] for _ in range(GEAR_SLOT_COUNT)]
            types: list[Counter[str]] = [Counter() for _ in range(GEAR_SLOT_COUNT)]
            for apostle in self.apostles:
                rows = apostle.get("ranks", [])
                if rank > len(rows):
                    continue
                for index, ref in enumerate(rows[rank - 1][:GEAR_SLOT_COUNT]):
                    item = self._items_by_ref.get(ref)
                    if item is None:
                        continue
                    totals[index].append(sum(item.get("stats", {}).values()))
                    types[index][item["slot"]] += 1
            self.slot_powers[rank] = [
                mean(values) / GEAR_POWER_DIVISOR if values else 0.0
                for values in totals
            ]
            self.slot_types[rank] = [
                (counter.most_common(1)[0][0] if counter else "weapon")
                for counter in types
            ]
            # 6부위를 모두 합친 표준 전투력(강화 전).
            self.rank_powers[rank] = sum(
                round(power) for power in self.slot_powers[rank]
            )

        # 도감에 없는 상위 랭크는 마지막 구간의 증가폭을 그대로 이어 붙인다.
        step = (
            [
                self.slot_powers[data_rank][index]
                - self.slot_powers[data_rank - 1][index]
                for index in range(GEAR_SLOT_COUNT)
            ]
            if data_rank >= 2
            else [0.0] * GEAR_SLOT_COUNT
        )
        for rank in range(min(MAX_RANK, data_rank) + 1, MAX_RANK + 1):
            previous = self.slot_powers[rank - 1]
            self.slot_powers[rank] = [
                previous[index] + step[index] for index in range(GEAR_SLOT_COUNT)
            ]
            self.slot_types[rank] = list(self.slot_types[data_rank])
            self.rank_powers[rank] = sum(
                round(power) for power in self.slot_powers[rank]
            )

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

    def power_for_rank(self, rank: int) -> int:
        """장비 랭크가 기여하는 표준 전투력(강화 전)."""
        return self.rank_powers.get(max(1, min(int(rank), MAX_RANK)), 0)

    def slot_type(self, rank: int, slot: int) -> str:
        """해당 랭크·부위에서 가장 많이 쓰인 장비 유형 키."""
        rank = max(1, min(int(rank), MAX_RANK))
        index = max(1, min(int(slot), GEAR_SLOT_COUNT)) - 1
        return self.slot_types.get(rank, ["weapon"] * GEAR_SLOT_COUNT)[index]

    def slot_type_name(self, rank: int, slot: int) -> str:
        """해당 랭크·부위의 장비 유형 표시명(무기·방어구·장신구)."""
        return self.slot_name(self.slot_type(rank, slot))

    def slot_label(self, rank: int, slot: int) -> str:
        return f"{max(1, min(int(slot), GEAR_SLOT_COUNT))}부위 · {self.slot_type_name(rank, slot)}"

    def slot_power(self, rank: int, slot: int, enhance: int = 0) -> int:
        """해당 랭크·부위의 표준 능력치. 강화 단계마다 20%씩 오른다."""
        rank = max(1, min(int(rank), MAX_RANK))
        index = max(1, min(int(slot), GEAR_SLOT_COUNT)) - 1
        base = self.slot_powers.get(rank, [0.0] * GEAR_SLOT_COUNT)[index]
        bonus = 100 + ENHANCE_PCT_PER_LEVEL * max(0, int(enhance))
        return round(base * bonus / 100)

    def gear_power(self, rank: int, enhances: dict[int, int] | None = None) -> int:
        """6부위 강화 단계를 반영한 장비 전투력."""
        values = enhances or {}
        return sum(
            self.slot_power(rank, slot, values.get(slot, 0))
            for slot in range(1, GEAR_SLOT_COUNT + 1)
        )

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


_CATALOG: GearCatalog | None = None


def catalog() -> GearCatalog:
    """프로세스 공용 장비 도감."""
    global _CATALOG
    if _CATALOG is None:
        _CATALOG = GearCatalog.load()
    return _CATALOG


def gear_power_for_rank(rank: int) -> int:
    """장비 랭크의 표준 전투력(강화 전)."""
    return catalog().power_for_rank(rank)


def slot_power(rank: int, slot: int, enhance: int = 0) -> int:
    """해당 랭크·부위의 표준 능력치."""
    return catalog().slot_power(rank, slot, enhance)


def slot_type_name(rank: int, slot: int) -> str:
    return catalog().slot_type_name(rank, slot)


def slot_label(rank: int, slot: int) -> str:
    return catalog().slot_label(rank, slot)


def gear_power(rank: int, enhances: dict[int, int] | None = None) -> int:
    """6부위 강화 단계를 반영한 장비 전투력."""
    return catalog().gear_power(rank, enhances)
