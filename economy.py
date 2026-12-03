"""트릭컬 봇의 성장·경제 규칙.

디스코드나 DB에 의존하지 않는 순수 함수/상수 모음이라 계산 규칙을 따로 검증하기 쉽다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Final

# ---------------------------------------------------------------- 재화
CURRENCIES: Final[tuple[str, ...]] = (
    "gold",
    "pollen",
    "crayon",
    "eleif",
    "macaron",
    "shukaron",
    "refine_stone",
    "refine_stone_mid",
    "refine_stone_high",
    "common_cert",
    "apostle",
    "marshmallow",
    "marshmallow_mid",
    "marshmallow_high",
    "whistle",
    "light",
)

CURRENCY_NAMES: Final[dict[str, str]] = {
    "gold": "골드",
    "pollen": "꽃가루",
    # DB 키는 기존 데이터 호환을 위해 crayon 을 유지하고 표시명만 바꾼다.
    "crayon": "크레파스",
    "eleif": "엘리프",
    "macaron": "모카롱",
    "shukaron": "슈카롱",
    "refine_stone": "하급 제련석",
    "refine_stone_mid": "중급 제련석",
    "refine_stone_high": "상급 제련석",
    "common_cert": "1성 공동 교단 증명서",
    "apostle": "사도 증명서",
    "marshmallow": "마시멜로",
    "marshmallow_mid": "중급 마시멜로",
    "marshmallow_high": "상급 마시멜로",
    "whistle": "호루라기",
    "light": "빛",
}

STARTING_BALANCE: Final[dict[str, int]] = {
    "gold": 1000,
    "pollen": 0,
    "crayon": 100,
    "eleif": 0,
    "macaron": 0,
    "shukaron": 0,
    "refine_stone": 0,
    "refine_stone_mid": 0,
    "refine_stone_high": 0,
    "common_cert": 0,
    "apostle": 0,
    "marshmallow": 0,
    "marshmallow_mid": 0,
    "marshmallow_high": 0,
    "whistle": 0,
    "light": 0,
}

# ---------------------------------------------------------------- 권한
# 지출이 무한한 권한 (서버 관리)
UNLIMITED_PERMISSION: Final[str] = "manage_guild"
# 재화를 찍어내는 무한 송금 권한 (관리자)
UNLIMITED_TRANSFER_PERMISSION: Final[str] = "administrator"

# ---------------------------------------------------------------- 성장
MAX_STAR: Final[int] = 5
MAX_ASIDE_LEVEL: Final[int] = 10
MAX_GEAR_RANK: Final[int] = 13
# 장비는 6부위이며 부위마다 +5까지 강화할 수 있다.
GEAR_SLOT_COUNT: Final[int] = 6
MAX_GEAR_ENHANCE: Final[int] = 5

# 종합 전투력 가중치
COMBAT_POWER_PER_LEVEL: Final[int] = 100
COMBAT_POWER_PER_SKILL_LEVEL: Final[int] = 250
# 어사이드는 5성부터 열린다.
ASIDE_UNLOCK_STAR: Final[int] = 5
DEFAULT_CLASS: Final[str] = "딜러"
DEFAULT_PERSONALITY: Final[str] = "활발"

# 사도 설정에서 고르는 역할군 (같은 이름의 디스코드 역할도 지급된다)
CHARACTER_CLASSES: Final[dict[str, str]] = {
    "탱커": "든든한 방어로 팀을 지킨다",
    "딜러": "높은 공격력으로 적을 쓰러뜨린다",
    "서포터": "아군을 회복하고 강화한다",
}

# 사도 성격
CHARACTER_PERSONALITIES: Final[dict[str, str]] = {
    "우울": "조용하고 생각이 깊다",
    "활발": "어디서나 웃음이 끊이지 않는다",
    "순수": "세상 모든 것을 처음 보는 듯하다",
    "광기": "예측할 수 없는 행동으로 웃음을 준다",
    "냉정": "감정을 잘 드러내지 않는다",
}

# 성급별 레벨 상한. 5성(None)은 무제한.
MAX_LEVEL_BY_STAR: Final[dict[int, int | None]] = {
    1: 30,
    2: 45,
    3: 60,
    4: 80,
    5: None,
}

# 돌파 비용: 현재 성급 -> 다음 성급.
# 실제 트릭컬처럼 1→2성은 1성 공동 교단 증명서, 2성 이상은 사도 증명서를 쓴다.
BREAKTHROUGH_COSTS: Final[dict[int, dict[str, int]]] = {
    1: {"gold": 30_000, "common_cert": 12},
    2: {"gold": 100_000, "apostle": 20},
    3: {"gold": 200_000, "apostle": 25},
    4: {"gold": 500_000, "apostle": 50},
}

# ---------------------------------------------------------------- 종합 전투력

def level_power(level: int) -> int:
    """레벨이 기여하는 전투력."""
    return max(level, 1) * COMBAT_POWER_PER_LEVEL


def skill_power(skill_level: int) -> int:
    """스킬 레벨이 기여하는 전투력."""
    return max(skill_level, 1) * COMBAT_POWER_PER_SKILL_LEVEL


def combat_power(
    level: int,
    skill_level: int,
    board_power: int,
    gear_power: int,
    plaza_power: int = 0,
) -> int:
    """레벨·스킬·보드·장비·광장을 합친 종합 전투력."""
    return (
        level_power(level)
        + skill_power(skill_level)
        + max(board_power, 0)
        + max(gear_power, 0)
        + max(plaza_power, 0)
    )


# 제련석은 랭크 구간에 따라 하급·중급·상급을 쓴다.
# 11랭까지는 공개 자료의 구간을 따르고, 12~13랭은 상급을 그대로 쓴다(근사치).
GEAR_STONE_BY_RANK: Final[dict[int, str]] = {
    1: "refine_stone",
    2: "refine_stone",
    3: "refine_stone",
    4: "refine_stone",
    5: "refine_stone_mid",
    6: "refine_stone_mid",
    7: "refine_stone_mid",
    8: "refine_stone_high",
    9: "refine_stone_high",
    10: "refine_stone_high",
    11: "refine_stone_high",
    12: "refine_stone_high",
    13: "refine_stone_high",
}

# 장비 강화(+1~+5) 비용. 실제 트릭컬의 +1강 비용(제련석 4 + 골드 20,000)을
# 기준으로 단계마다 선형으로 올린 근사치다. 공개된 단계별 전체 표는 없다.
GEAR_ENHANCE_AMOUNTS: Final[dict[int, int]] = {
    1: 4,
    2: 8,
    3: 12,
    4: 16,
    5: 20,
}
GEAR_ENHANCE_GOLD: Final[dict[int, int]] = {
    1: 20_000,
    2: 40_000,
    3: 60_000,
    4: 80_000,
    5: 100_000,
}


def gear_stone(rank: int) -> str:
    """해당 장비 랭크에 쓰는 제련석 키."""
    clamped = max(1, min(int(rank), MAX_GEAR_RANK))
    return GEAR_STONE_BY_RANK.get(clamped, "refine_stone")


def gear_enhance_cost(rank: int, enhance: int) -> dict[str, int]:
    """현재 랭크·강화 단계에서 다음 단계(+1)로 올리는 비용."""
    target = max(0, min(enhance, MAX_GEAR_ENHANCE - 1)) + 1
    return {
        "gold": GEAR_ENHANCE_GOLD[target],
        gear_stone(rank): GEAR_ENHANCE_AMOUNTS[target],
    }


def gear_enhance_refund(rank: int, enhance: int) -> dict[str, int]:
    """랭크업으로 강화가 초기화될 때 돌려받는 제련석(투입량의 절반)."""
    spent = sum(
        GEAR_ENHANCE_AMOUNTS[level]
        for level in range(1, max(0, min(enhance, MAX_GEAR_ENHANCE)) + 1)
    )
    return {gear_stone(rank): spent // 2} if spent else {}


def gear_refund_total(rank: int, enhances: list[int] | tuple[int, ...]) -> dict[str, int]:
    """6부위 강화를 모두 초기화할 때 돌려받는 제련석 합계."""
    total: dict[str, int] = {}
    for enhance in enhances:
        for currency, amount in gear_enhance_refund(rank, enhance).items():
            total[currency] = total.get(currency, 0) + amount
    return total


def gear_rank_up_cost(rank: int) -> dict[str, int]:
    """현재 장비 랭크에서 6부위를 다음 랭크로 한 번에 올리는 비용.

    실제 트릭컬은 장비 재료·도안으로 6부위를 제작하지만, 봇은 제련석과 골드로
    단순화했다. 제련석 등급은 다음 랭크의 구간을 따른다.
    """
    target = max(1, min(rank, MAX_GEAR_RANK - 1)) + 1
    return {"gold": 20_000 * target, gear_stone(target): 4 * target}


# 랭크업에 필요한 사도 레벨. 실제 트릭컬은 2023년 11월 패치로 장비 레벨 제한이
# 폐지됐지만, 봇에서는 성장 페이싱을 위해 폐지 전 제한을 기준으로 둔다.
# 공개된 폐지 전 제한은 6랭 42 · 7랭 56 · 8랭 70이고, 9~13랭은 +14씩 늘린 근사치다.
GEAR_RANK_LEVEL: Final[dict[int, int]] = {
    1: 0,
    2: 0,
    3: 0,
    4: 0,
    5: 0,
    6: 42,
    7: 56,
    8: 70,
    9: 84,
    10: 98,
    11: 112,
    12: 126,
    13: 140,
}


def gear_rank_level_required(rank: int) -> int:
    """현재 랭크에서 다음 랭크로 올리는 데 필요한 사도 레벨."""
    target = max(1, min(int(rank), MAX_GEAR_RANK - 1)) + 1
    return GEAR_RANK_LEVEL.get(target, 0)


def gear_rank_level_ok(level: int, rank: int) -> bool:
    """현재 레벨로 해당 랭크업이 가능한지."""
    return max(int(level), 1) >= gear_rank_level_required(rank)


# ---------------------------------------------------------------- 출석
ATTENDANCE_BASE: Final[dict[str, int]] = {"gold": 200, "crayon": 20}
ATTENDANCE_STREAK_BONUS: Final[int] = 50
ATTENDANCE_STREAK_BONUS_CAP: Final[int] = 7
DAY_TIMEZONE_OFFSET_HOURS: Final[int] = 9  # KST 기준으로 날짜가 바뀐다

# ---------------------------------------------------------------- 퀘스트
@dataclass(frozen=True, slots=True)
class Quest:
    key: str
    title: str
    goal: int
    rewards: dict[str, int]


QUEST_TEMPLATES: Final[tuple[Quest, ...]] = (
    Quest("chat", "대화 10회", 10, {"gold": 300}),
    Quest("purchase", "상점에서 1회 구매", 1, {"crayon": 30}),
    Quest("breakthrough", "돌파 1회", 1, {"shukaron": 10}),
    Quest("gear_enhance", "장비 강화 1회", 1, {"refine_stone": 4}),
)
QUEST_BY_KEY: Final[dict[str, Quest]] = {quest.key: quest for quest in QUEST_TEMPLATES}

# ---------------------------------------------------------------- 시즌
SEASON_LENGTH_DAYS: Final[int] = 30
SEASON_REWARDS: Final[dict[int, dict[str, int]]] = {
    1: {"gold": 5000, "macaron": 500},
    2: {"gold": 3000, "macaron": 300},
    3: {"gold": 1000, "macaron": 100},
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


# 레벨업 보상: 매 레벨 골드, 5레벨마다 엘리프, 10레벨마다 모카롱,
# 15레벨마다 크레파스를 추가로 지급한다.
LEVEL_UP_GOLD_BASE: Final[int] = 50
LEVEL_UP_GOLD_PER_LEVEL: Final[int] = 10


def level_up_rewards(level: int) -> dict[str, int]:
    """해당 레벨에 도달했을 때 받는 보상."""
    level = max(level, 1)
    rewards: dict[str, int] = {
        "gold": LEVEL_UP_GOLD_BASE + level * LEVEL_UP_GOLD_PER_LEVEL
    }
    if level % 5 == 0:
        rewards["eleif"] = 1
    if level % 10 == 0:
        rewards["macaron"] = 10
    if level % 15 == 0:
        rewards["crayon"] = 20
    return rewards


def level_up_rewards_between(start_level: int, end_level: int) -> dict[str, int]:
    """여러 레벨을 한 번에 올렸을 때 받는 보상 합계."""
    total: dict[str, int] = {}
    for level in range(max(start_level, 0) + 1, max(end_level, 0) + 1):
        for currency, amount in level_up_rewards(level).items():
            total[currency] = total.get(currency, 0) + amount
    return total


def apply_xp(level: int, xp: int, star: int, gained: int) -> Progress:
    """경험치를 더하고, 상한까지 자동으로 레벨업시킨다.

    상한에 도달하면 경험치는 다음 레벨 요구량까지만 쌓아 둔다.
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


def attendance_rewards(streak: int) -> dict[str, int]:
    """연속 출석 일수에 따른 보상."""
    bonus = min(max(streak - 1, 0), ATTENDANCE_STREAK_BONUS_CAP) * ATTENDANCE_STREAK_BONUS
    rewards = dict(ATTENDANCE_BASE)
    rewards["gold"] += bonus
    return rewards


def day_key(
    offset_hours: int = DAY_TIMEZONE_OFFSET_HOURS, now: datetime | None = None
) -> str:
    """KST 기준 날짜 키 (YYYY-MM-DD)."""
    moment = now or datetime.now(timezone.utc)
    return (moment + timedelta(hours=offset_hours)).date().isoformat()


def _clamp_star(star: int) -> int:
    return max(1, min(star, MAX_STAR))


# ---------------------------------------------------------------- 던전 음성 채널
@dataclass(frozen=True)
class Dungeon:
    key: str
    name: str
    currency: str
    per_tick: int


DUNGEON_TICK_SECONDS: Final[int] = 600  # 10분마다 정산
DUNGEON_ENTRY_CURRENCY: Final[str] = "eleif"
DUNGEON_ENTRY_AMOUNT: Final[int] = 10
DUNGEON_ENTRY_COOLDOWN_SECONDS: Final[int] = 3600

DUNGEONS: Final[tuple[Dungeon, ...]] = (
    Dungeon("bakery", "비밀의 베이커리", "macaron", 5),
    Dungeon("gta", "GTA", "gold", 150),
    Dungeon("getchu", "겟츄크레용", "crayon", 3),
    Dungeon("clone", "클론 팩토리", "apostle", 1),
    Dungeon("sugarfree", "슈가 프리", "marshmallow", 3),
    Dungeon("forge", "장비 제련소", "refine_stone", 3),
    # 중·상급 제련석도 던전에서 나오게 해 상점만으로 수급이 몰리지 않도록 한다.
    Dungeon("drill_mid", "단기 속성반 (중급)", "refine_stone_mid", 2),
    Dungeon("drill_high", "단기 속성반 (상급)", "refine_stone_high", 1),
    Dungeon("excavator", "세계수 굴착기지", "light", 8),
)
DUNGEON_BY_KEY: Final[dict[str, Dungeon]] = {dungeon.key: dungeon for dungeon in DUNGEONS}


def dungeon_reward(elapsed_seconds: float, per_tick: int) -> tuple[int, float]:
    """체류 시간에서 지급할 개수와 남은 초를 계산한다."""
    if elapsed_seconds <= 0 or per_tick <= 0:
        return 0, max(elapsed_seconds, 0.0)
    ticks = int(elapsed_seconds // DUNGEON_TICK_SECONDS)
    return ticks * per_tick, elapsed_seconds - ticks * DUNGEON_TICK_SECONDS


# ---------------------------------------------------------------- 스킬
MAX_SKILL_LEVEL: Final[int] = 13
# 실제 트릭컬은 기본 상한 10레벨이고, 어사이드를 승급할수록 상한이 1씩 열린다.
SKILL_BASE_MAX_LEVEL: Final[int] = 10
SKILL_XP_BONUS_PCT: Final[int] = 3

# 실제 트릭컬 스킬 강화표(2~13레벨). 하급 마시멜로는 기존 marshmallow 키를 쓴다.
# 출처: 공개된 트릭컬 리바이브 스킬 강화 비용표.
SKILL_COSTS: Final[dict[int, dict[str, int]]] = {
    2: {"marshmallow": 15, "gold": 20_000},
    3: {"marshmallow": 20, "gold": 20_000},
    4: {"marshmallow": 25, "gold": 20_000},
    5: {"marshmallow": 30, "marshmallow_mid": 10, "gold": 20_000},
    6: {"marshmallow": 40, "marshmallow_mid": 12, "gold": 100_000},
    7: {"marshmallow": 50, "marshmallow_mid": 14, "gold": 100_000},
    8: {"marshmallow": 60, "marshmallow_mid": 16, "marshmallow_high": 5, "gold": 100_000},
    9: {"marshmallow": 70, "marshmallow_mid": 18, "marshmallow_high": 10, "gold": 100_000},
    10: {"marshmallow": 80, "marshmallow_mid": 20, "marshmallow_high": 15, "gold": 100_000},
    11: {"marshmallow": 160, "marshmallow_mid": 40, "marshmallow_high": 30, "gold": 100_000},
    12: {"marshmallow": 200, "marshmallow_mid": 70, "marshmallow_high": 50, "gold": 100_000},
    13: {"marshmallow": 240, "marshmallow_mid": 100, "marshmallow_high": 70, "gold": 200_000},
}


def skill_level_cap(aside_level: int) -> int:
    """어사이드 레벨로 열리는 스킬 상한. 어사이드 Lv.1 → 10, Lv.4 → 13."""
    bonus = max(0, int(aside_level) - 1)
    return min(MAX_SKILL_LEVEL, SKILL_BASE_MAX_LEVEL + bonus)


def skill_required_aside(cap: int) -> int:
    """해당 스킬 상한을 열기 위한 최소 어사이드 레벨."""
    return max(1, int(cap) - SKILL_BASE_MAX_LEVEL + 1)


def skill_cost(skill_level: int) -> dict[str, int]:
    """현재 스킬 레벨에서 다음 레벨까지 필요한 재화."""
    target = max(1, min(skill_level, MAX_SKILL_LEVEL)) + 1
    return dict(SKILL_COSTS.get(target, {}))


def skill_bonus_pct(skill_level: int) -> int:
    """스킬 레벨로 얻는 경험치 보너스(%). 1레벨은 0%."""
    return max(0, min(skill_level, MAX_SKILL_LEVEL) - 1) * SKILL_XP_BONUS_PCT


def apply_skill_bonus(amount: int, skill_level: int) -> int:
    """경험치에 스킬 보너스를 적용한 값."""
    if amount <= 0:
        return 0
    return amount * (100 + skill_bonus_pct(skill_level)) // 100


# ---------------------------------------------------------------- 연회장·요리·호감도
@dataclass(frozen=True)
class Dish:
    """연회장에서 사도에게 대접하는 요리."""

    key: str
    name: str
    emoji: str
    affinity: int
    costs: dict[str, int]


DISHES: Final[tuple[Dish, ...]] = (
    Dish("cookie", "모카롱 쿠키", "\U0001F36A", 25, {"macaron": 20}),
    Dish("cake", "마시멜로 케이크", "\U0001F370", 40, {"marshmallow": 10, "macaron": 10}),
    Dish("feast", "황금 연회 정찬", "\U0001F371", 120, {"gold": 2000, "marshmallow": 20}),
)
DISH_BY_KEY: Final[dict[str, Dish]] = {dish.key: dish for dish in DISHES}

AFFINITY_MAX: Final[int] = 1000
AFFINITY_LEVEL_STEP: Final[int] = 250
AFFINITY_MAX_LEVEL: Final[int] = AFFINITY_MAX // AFFINITY_LEVEL_STEP + 1  # 5
AFFINITY_REWARDS: Final[dict[int, dict[str, int]]] = {
    2: {"macaron": 200},
    3: {"crayon": 100},
    4: {"marshmallow": 30},
    5: {"eleif": 2},
}


def affinity_level(points: int) -> int:
    """호감도 포인트로 계산한 단계(1~5)."""
    return 1 + min(max(points, 0), AFFINITY_MAX) // AFFINITY_LEVEL_STEP


def affinity_reward(level: int) -> dict[str, int]:
    """해당 단계에 도달했을 때 받는 보상."""
    return dict(AFFINITY_REWARDS.get(level, {}))


def affinity_progress(points: int) -> tuple[int, int]:
    """현재 단계에서 쌓은 포인트와 다음 단계까지 필요한 포인트."""
    if points >= AFFINITY_MAX:
        return AFFINITY_MAX, AFFINITY_MAX
    level = affinity_level(points)
    base = (level - 1) * AFFINITY_LEVEL_STEP
    return points - base, AFFINITY_LEVEL_STEP


# ---------------------------------------------------------------- 캬롯의 정원
@dataclass(frozen=True)
class Crop:
    """정원에서 키우는 작물. 씨앗은 골드로 사고, 시간이 지나면 수확한다."""

    key: str
    name: str
    seed_cost: int
    grow_seconds: int
    currency: str
    yield_amount: int
    lucky_chance: float
    emoji: str


GARDEN_SLOTS: Final[int] = 4
GARDEN_LUCKY_MULTIPLIER: Final[int] = 2

GARDEN_CROPS: Final[tuple[Crop, ...]] = (
    Crop("moka", "모카롱 새싹", 300, 30 * 60, "pollen", 360, 0.10, "\U0001F331"),
    Crop("crayon", "크레파스 꽃", 500, 120 * 60, "pollen", 700, 0.10, "\U0001F337"),
    Crop("gold", "황금 열매", 800, 240 * 60, "pollen", 1200, 0.08, "\U0001F33B"),
    Crop("marshmallow", "마시멜로 솜", 900, 480 * 60, "pollen", 2200, 0.10, "\U0001F361"),
)
GARDEN_BY_KEY: Final[dict[str, Crop]] = {crop.key: crop for crop in GARDEN_CROPS}


def crop_ready_at(crop: Crop, planted_at: int) -> int:
    """수확할 수 있게 되는 시각."""
    return planted_at + crop.grow_seconds


def crop_remaining(crop: Crop, planted_at: int, now: int) -> int:
    """수확까지 남은 초. 다 자랐으면 0."""
    return max(0, crop_ready_at(crop, planted_at) - now)


def crop_is_ready(crop: Crop, planted_at: int, now: int) -> bool:
    return crop_remaining(crop, planted_at, now) == 0


def crop_harvest(crop: Crop, roll: float) -> tuple[int, bool]:
    """수확량과 행운 여부. roll 은 0 이상 1 미만의 난수."""
    lucky = roll < crop.lucky_chance
    return crop.yield_amount * (GARDEN_LUCKY_MULTIPLIER if lucky else 1), lucky

# ---------------------------------------------------------------- 사도 보드
@dataclass(frozen=True, slots=True)
class BoardNode:
    """보드 한 칸. 크레파스로 칠하면 스탯이 오른다."""

    key: str
    gate: int
    index: int
    stat: str
    grade: str
    amount: int


BOARD_STATS: Final[dict[str, str]] = {
    "attack": "공격력",
    "hp": "체력",
    "crit": "치명타",
    "crit_dmg": "치명 피해",
    "crit_res": "치명타 저항",
    "crit_dmg_res": "치명 피해 저항",
    "p_def": "물리 방어력",
    "m_def": "마법 방어력",
}
# 칸 등급. 하급·중급은 칠한 사도만, 상급·최상급은 내 모든 사도에게 적용된다.
BOARD_CURRENCY: Final[str] = "crayon"
BOARD_GRADE_NAMES: Final[dict[str, str]] = {
    "lower": "하급",
    "mid": "중급",
    "upper": "상급",
    "top": "최상급",
}
# 1관문 기준 비용. 실제 공개 수치가 확인된 상급(3) · 최상급(2)을 기준으로
# 하급·중급은 1·2로 두었다. 관문마다 1×/2×/3× 로 늘어난다.
BOARD_GRADE_COST: Final[dict[str, int]] = {
    "lower": 1,
    "mid": 2,
    "upper": 3,
    "top": 2,
}
BOARD_SHARED_GRADES: Final[tuple[str, ...]] = ("upper", "top")
BOARD_MAX_GATE: Final[int] = 3
BOARD_GATE_STAR: Final[dict[int, int]] = {2: 3, 3: 4}
BOARD_GATE_COSTS: Final[dict[int, dict[str, int]]] = {
    2: {"common_cert": 5},
    3: {"apostle": 5},
}

BOARD_NODES: Final[tuple[BoardNode, ...]] = (
    # 1관문
    BoardNode("g1-1", 1, 1, "crit", "lower", 8),
    BoardNode("g1-2", 1, 2, "crit", "lower", 8),
    BoardNode("g1-3", 1, 3, "hp", "mid", 8),
    BoardNode("g1-4", 1, 4, "attack", "lower", 6),
    BoardNode("g1-5", 1, 5, "crit", "upper", 8),
    BoardNode("g1-6", 1, 6, "attack", "mid", 6),
    BoardNode("g1-7", 1, 7, "crit_dmg", "lower", 8),
    BoardNode("g1-8", 1, 8, "crit_dmg_res", "top", 8),
    # 2관문
    BoardNode("g2-1", 2, 1, "hp", "lower", 8),
    BoardNode("g2-2", 2, 2, "crit", "lower", 8),
    BoardNode("g2-3", 2, 3, "crit_dmg_res", "upper", 8),
    BoardNode("g2-4", 2, 4, "attack", "lower", 6),
    BoardNode("g2-5", 2, 5, "hp", "mid", 8),
    BoardNode("g2-6", 2, 6, "attack", "upper", 6),
    BoardNode("g2-7", 2, 7, "crit_dmg", "top", 8),
    BoardNode("g2-8", 2, 8, "p_def", "lower", 10),
    # 3관문
    BoardNode("g3-1", 3, 1, "attack", "lower", 6),
    BoardNode("g3-2", 3, 2, "crit", "mid", 8),
    BoardNode("g3-3", 3, 3, "m_def", "lower", 10),
    BoardNode("g3-4", 3, 4, "hp", "lower", 8),
    BoardNode("g3-5", 3, 5, "hp", "upper", 8),
    BoardNode("g3-6", 3, 6, "crit_dmg", "mid", 8),
    BoardNode("g3-7", 3, 7, "crit_res", "top", 8),
    BoardNode("g3-8", 3, 8, "attack", "top", 6),
)
BOARD_BY_KEY: Final[dict[str, BoardNode]] = {node.key: node for node in BOARD_NODES}


def board_nodes(gate: int) -> tuple[BoardNode, ...]:
    """해당 관문의 칸 목록 (칠하는 순서)."""
    return tuple(node for node in BOARD_NODES if node.gate == gate)


def board_node_cost(node: BoardNode) -> int:
    """칸을 칠하는 데 드는 크레파스. 관문 배수는 1×/2×/3×."""
    return BOARD_GRADE_COST[node.grade] * node.gate


def board_node_name(node: BoardNode) -> str:
    """칸에 적힌 효과 문구."""
    label = BOARD_STATS[node.stat]
    if node.grade == "top":
        return f"{label} {node.amount}%"
    return f"{label} +{node.amount}"


def board_totals(own: set[str], shared: set[str]) -> dict[str, dict[str, int]]:
    """칠한 칸에서 스탯 합계(고정치·%·최종)를 계산한다."""
    totals: dict[str, dict[str, int]] = {
        stat: {"flat": 0, "pct": 0, "total": 0} for stat in BOARD_STATS
    }

    def apply(node: BoardNode) -> None:
        entry = totals[node.stat]
        if node.grade == "top":
            entry["pct"] += node.amount
        else:
            entry["flat"] += node.amount

    for key in own:
        node = BOARD_BY_KEY.get(key)
        if node is not None:
            apply(node)
    for key in shared:
        if key in own:
            continue
        node = BOARD_BY_KEY.get(key)
        if node is not None and node.grade in BOARD_SHARED_GRADES:
            apply(node)
    for entry in totals.values():
        entry["total"] = entry["flat"] * (100 + entry["pct"]) // 100
    return totals


def board_power(totals: dict[str, dict[str, int]]) -> int:
    """스탯 합계로 계산한 전투력."""
    return sum(entry["total"] for entry in totals.values())


BOARD_POWER_PER_PERCENT: Final[int] = 10
BOARD_BONUS_CAP_PCT: Final[int] = 15


def board_bonus_pct(power: int) -> int:
    """보드 전투력으로 얻는 보상 보너스(%)."""
    return min(max(power, 0) // BOARD_POWER_PER_PERCENT, BOARD_BONUS_CAP_PCT)


def apply_board_bonus(amount: int, power: int) -> int:
    """던전·정원 보상에 보드 보너스를 적용한다."""
    if amount <= 0:
        return 0
    return amount * (100 + board_bonus_pct(power)) // 100


# ---------------------------------------------------------------- 모여라 사도 (빛나라 사도)
@dataclass(frozen=True, slots=True)
class PlazaStat:
    """광장에 모인 사도가 올려 주는 스탯 한 종류."""

    key: str
    name: str
    per_level: int


# 실제 트릭컬은 HP·물공·마공·물방·마방·치명타·치명 피해·치명타 저항·치명 피해 저항
# 9종을 따로 모으지만, 봇에서는 읽기 쉽도록 3종으로 줄였다.
PLAZA_STATS: Final[tuple[PlazaStat, ...]] = (
    PlazaStat("attack", "공격력", 2),
    PlazaStat("hp", "체력", 10),
    PlazaStat("crit", "치명타", 1),
)
PLAZA_BY_KEY: Final[dict[str, PlazaStat]] = {stat.key: stat for stat in PLAZA_STATS}
# 실제 최대 레벨과 같다.
PLAZA_MAX_LEVEL: Final[int] = 99
PLAZA_CURRENCY: Final[str] = "light"
PLAZA_WHISTLE: Final[str] = "whistle"
# 빛나라 사도(보너스 2배) 지정 비용. 실제는 호루라기 300개지만 봇 수급에 맞춰 줄였다.
PLAZA_SHINE_WHISTLE_COST: Final[int] = 30
PLAZA_SHINE_MULTIPLIER: Final[int] = 2
# 레벨당 빛 비용 단위(실제 ×10 → 봇 ×2). 1트랙 Lv.99 = 9,900빛.
PLAZA_COST_UNIT: Final[int] = 2


def plaza_level_cost(level: int) -> int:
    """다음 광장 레벨에 필요한 빛.

    실제 규칙은 빛 레벨 × 10 이지만, 그대로 쓰면 1트랙 Lv.99 에 49,500빛이 들어
    봇의 다른 재화 규모(스킬 마시멜로 990 등)와 100배 이상 벌어진다.
    광장 전체를 3~4개월 목표로 맞추기 위해 레벨당 단위를 2로 줄였다.
    """
    return (max(int(level), 0) + 1) * PLAZA_COST_UNIT


def plaza_bonus(stat_key: str, level: int, shining: bool = False) -> int:
    """광장 보너스 수치. 빛나라 사도는 2배로 받는다."""
    stat = PLAZA_BY_KEY.get(stat_key)
    if stat is None:
        return 0
    level = max(0, min(int(level), PLAZA_MAX_LEVEL))
    bonus = stat.per_level * level
    return bonus * (PLAZA_SHINE_MULTIPLIER if shining else 1)


def plaza_total(levels: dict[str, int], shining: str | None = None) -> int:
    """광장 전체 보너스 합계(전투력)."""
    return sum(
        plaza_bonus(key, level, shining=key == shining)
        for key, level in levels.items()
    )
