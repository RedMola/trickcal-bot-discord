"""트릭컬 봇의 성장·재화 규칙.

디스코드나 DB에 의존하지 않는 순수 함수 모음이라 계산 규칙을 따로 검증하기 쉽다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

# 재화 키와 표시 이름
CURRENCIES: Final[tuple[str, ...]] = ("gold", "crayon", "eleif", "macaron", "shukaron")

CURRENCY_NAMES: Final[dict[str, str]] = {
    "gold": "골드",
    "crayon": "크레용",
    "eleif": "엘리프",
    "macaron": "모카롱",
    "shukaron": "슈카롱",
}

MAX_STAR: Final[int] = 5
MAX_ASIDE_LEVEL: Final[int] = 10

# 이 권한을 가진 유저(서버 매니저)는 지출이 무한하다.
UNLIMITED_PERMISSION: Final[str] = "manage_guild"

# 재화를 찍어내는 무한 송금은 관리자에게만 허용한다.
UNLIMITED_TRANSFER_PERMISSION: Final[str] = "administrator"

# 첫 지갑 생성 시 지급되는 재화
STARTING_BALANCE: Final[dict[str, int]] = {
    "gold": 1000,
    "crayon": 100,
    "eleif": 0,
    "macaron": 0,
    "shukaron": 0,
}

# 성급별 레벨 상한. 5성(None)은 무제한.
MAX_LEVEL_BY_STAR: Final[dict[int, int | None]] = {
    1: 30,
    2: 45,
    3: 60,
    4: 80,
    5: None,
}

# 돌파 비용: 현재 성급 -> 다음 성급 (크레용 + 골드)
BREAKTHROUGH_COSTS: Final[dict[int, dict[str, int]]] = {
    1: {"gold": 500, "crayon": 50},
    2: {"gold": 1500, "crayon": 120},
    3: {"gold": 4000, "crayon": 300},
    4: {"gold": 10000, "crayon": 800},
}


@dataclass(frozen=True, slots=True)
class Progress:
    """경험치 적용 결과."""

    level: int
    xp: int
    levels_gained: int


def xp_to_next_level(level: int) -> int:
    """현재 레벨에서 다음 레벨까지 필요한 경험치."""
    return 60 + max(level, 1) * 40


def max_level_for_star(star: int) -> int | None:
    """성급에 따른 레벨 상한. None 이면 무제한."""
    return MAX_LEVEL_BY_STAR.get(_clamp_star(star))


def is_level_capped(level: int, star: int) -> bool:
    """지금 성급에서 레벨 상한에 도달했는지."""
    cap = max_level_for_star(star)
    return cap is not None and level >= cap


def breakthrough_cost(star: int) -> dict[str, int] | None:
    """현재 성급에서 돌파에 필요한 재화. 5성이면 None."""
    return BREAKTHROUGH_COSTS.get(_clamp_star(star))


def aside_cost(aside_level: int) -> int:
    """어사이드 레벨을 1 올리는 데 필요한 슈카롱."""
    return 5 * max(aside_level, 1)


def apply_xp(level: int, xp: int, star: int, gained: int) -> Progress:
    """경험치를 더하고, 상한까지 자동으로 레벨업시킨다.

    상한에 도달하면 경험치는 다음 레벨 요구량까지만 쌓아 둔다.
    (돌파하면 쌓인 경험치로 바로 이어서 레벨업할 수 있다.)
    """
    if gained < 0:
        raise ValueError("gained must be non-negative")

    level = max(level, 1)
    xp = max(xp, 0) + gained
    start_level = level
    cap = max_level_for_star(star)

    while cap is None or level < cap:
        need = xp_to_next_level(level)
        if xp < need:
            break
        xp -= need
        level += 1

    if cap is not None:
        level = min(level, cap)
        xp = min(xp, xp_to_next_level(level))

    return Progress(level=level, xp=xp, levels_gained=level - start_level)


def _clamp_star(star: int) -> int:
    return max(1, min(star, MAX_STAR))
