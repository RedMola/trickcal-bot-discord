"""모여라 사도 밸런스 수치 고정.

수급·비용 상수를 건드리면 여기서 먼저 깨지도록, 실제 계산 결과를 그대로 적어 둔다.
밸런스를 의도적으로 조정할 때는 이 표를 함께 갱신한다.
"""

import math
import unittest

import db
import economy

# 하루 플레이 가정: 음성 2시간 + 정원 1시간
VOICE_HOURS = 2
GARDEN_HOURS = 1


def _per_hour(per_tick: int) -> int:
    """10분 틱 보상을 시간당으로 환산한다."""
    return per_tick * 3600 // economy.DUNGEON_TICK_SECONDS


def _garden_pollen_per_hour() -> int:
    """정원 4칸에 가장 짧은 작물을 계속 심을 때의 꽃가루 수급."""
    crop = economy.GARDEN_BY_KEY["moka"]
    return economy.GARDEN_SLOTS * crop.yield_amount * 3600 // crop.grow_seconds


def _light_shop() -> tuple[int, int]:
    """꽃가루 상점 '빛 꽃가루'의 (가격 꽃가루, 빛) 쌍."""
    row = next(item for item in db.POLLEN_SHOP_SEED if item[0] == "빛 꽃가루")
    return row[3], row[6]


class PlazaBalanceTest(unittest.TestCase):
    def test_light_cost_curve(self) -> None:
        self.assertEqual(economy.PLAZA_MAX_LEVEL, 99)
        self.assertEqual(economy.PLAZA_COST_UNIT, 2)
        totals = {
            level: sum(economy.plaza_level_cost(L) for L in range(level))
            for level in (10, 30, 50, 99)
        }
        self.assertEqual(totals, {10: 110, 30: 930, 50: 2_550, 99: 9_900})
        self.assertEqual(economy.plaza_level_cost(0), 2)
        self.assertEqual(economy.plaza_level_cost(98), 198)

    def test_dungeon_light_supply(self) -> None:
        excavator = economy.DUNGEON_BY_KEY["excavator"]
        self.assertEqual(excavator.currency, "light")
        self.assertEqual(excavator.per_tick, 8)
        self.assertEqual(_per_hour(excavator.per_tick), 48)

    def test_shop_prices(self) -> None:
        seeds = {row[0]: row for row in (*db.SHOP_SEED, *db.POLLEN_SHOP_SEED)}
        light = seeds["빛 꽃가루"]
        self.assertEqual(
            (light[2], light[3], light[5], light[6]), ("pollen", 700, "light", 25)
        )
        whistle_gold = seeds["호루라기 꾸러미"]
        self.assertEqual(
            (whistle_gold[2], whistle_gold[3], whistle_gold[5], whistle_gold[6]),
            ("gold", 1_500, "whistle", 5),
        )
        whistle_pollen = seeds["호루라기 꽃다발"]
        self.assertEqual(
            (whistle_pollen[2], whistle_pollen[3], whistle_pollen[5], whistle_pollen[6]),
            ("pollen", 500, "whistle", 5),
        )

    def test_shine_cost_hours(self) -> None:
        """빛나라 지정(호루라기 30)이 실제로 감당 가능한지."""
        whistle_row = next(row for row in db.SHOP_SEED if row[0] == "호루라기 꾸러미")
        gold_price, per_pack = whistle_row[3], whistle_row[6]
        self.assertEqual((gold_price, per_pack), (1_500, 5))
        shine_gold = (gold_price // per_pack) * economy.PLAZA_SHINE_WHISTLE_COST
        self.assertEqual(shine_gold, 9_000)
        gta_per_hour = _per_hour(economy.DUNGEON_BY_KEY["gta"].per_tick)
        self.assertEqual(math.ceil(shine_gold / gta_per_hour), 10)

        pollen_row = next(
            row for row in db.POLLEN_SHOP_SEED if row[0] == "호루라기 꽃다발"
        )
        pollen_price = pollen_row[3]
        shine_pollen = (pollen_price // per_pack) * economy.PLAZA_SHINE_WHISTLE_COST
        self.assertEqual(shine_pollen, 3_000)
        self.assertEqual(
            math.ceil(shine_pollen / _garden_pollen_per_hour()), 2
        )

    def test_daily_light_budget_and_time_to_goal(self) -> None:
        """하루 음성 2시간 + 정원 1시간으로 한 트랙/세 트랙 완성까지 걸리는 날짜."""
        dungeon_per_hour = _per_hour(economy.DUNGEON_BY_KEY["excavator"].per_tick)
        self.assertEqual(dungeon_per_hour, 48)
        self.assertEqual(_garden_pollen_per_hour(), 2_880)
        pollen_price, light_amount = _light_shop()
        garden_per_hour = _garden_pollen_per_hour() * light_amount // pollen_price
        self.assertEqual(garden_per_hour, 102)

        daily = dungeon_per_hour * VOICE_HOURS + garden_per_hour * GARDEN_HOURS
        self.assertEqual(daily, 198)
        # 굴착기지가 전체 수급의 절반 가까이를 담당한다.
        self.assertGreaterEqual(dungeon_per_hour * VOICE_HOURS / daily, 0.45)

        track = sum(
            economy.plaza_level_cost(level)
            for level in range(economy.PLAZA_MAX_LEVEL)
        )
        self.assertEqual(math.ceil(track / daily), 50)
        self.assertEqual(math.ceil(track * 3 / daily), 150)


class ResourceBalanceTest(unittest.TestCase):
    """제련석·마시멜로·크레파스의 시간당 수급과 총 소요."""

    def test_dungeon_hourly_rates(self) -> None:
        rates = {
            name: _per_hour(economy.DUNGEON_BY_KEY[name].per_tick)
            for name in (
                "forge",
                "drill_mid",
                "drill_high",
                "sugarfree",
                "getchu",
                "gta",
            )
        }
        self.assertEqual(
            rates,
            {
                "forge": 18,
                "drill_mid": 12,
                "drill_high": 6,
                "sugarfree": 18,
                "getchu": 18,
                "gta": 900,
            },
        )
        self.assertEqual(economy.DUNGEON_BY_KEY["forge"].currency, "refine_stone")
        self.assertEqual(
            economy.DUNGEON_BY_KEY["sugarfree"].currency, "marshmallow"
        )
        self.assertEqual(economy.DUNGEON_BY_KEY["getchu"].currency, "crayon")

    def test_gear_stone_demand(self) -> None:
        stones = {
            "refine_stone": 0,
            "refine_stone_mid": 0,
            "refine_stone_high": 0,
        }
        for rank in range(1, economy.MAX_GEAR_RANK):
            for currency, amount in economy.gear_rank_up_cost(rank).items():
                if currency in stones:
                    stones[currency] += amount
        self.assertEqual(
            stones,
            {"refine_stone": 36, "refine_stone_mid": 72, "refine_stone_high": 252},
        )
        enhance = economy.GEAR_SLOT_COUNT * sum(
            economy.GEAR_ENHANCE_AMOUNTS.values()
        )
        self.assertEqual(enhance, 360)
        self.assertEqual(stones["refine_stone_high"] + enhance, 612)

    def test_skill_marshmallow_demand(self) -> None:
        totals = {"marshmallow": 0, "marshmallow_mid": 0, "marshmallow_high": 0}
        for level in range(1, economy.MAX_SKILL_LEVEL):
            for currency, amount in economy.skill_cost(level).items():
                if currency in totals:
                    totals[currency] += amount
        self.assertEqual(
            totals, {"marshmallow": 990, "marshmallow_mid": 300, "marshmallow_high": 180}
        )

    def test_board_crayon_demand(self) -> None:
        per_gate = {
            gate: sum(
                economy.board_node_cost(node) for node in economy.board_nodes(gate)
            )
            for gate in (1, 2, 3)
        }
        self.assertEqual(per_gate, {1: 13, 2: 28, 3: 42})
        self.assertEqual(sum(per_gate.values()), 83)

    def test_shop_unit_prices(self) -> None:
        seeds = {row[0]: row for row in (*db.SHOP_SEED, *db.POLLEN_SHOP_SEED)}

        def unit(name: str) -> int:
            return seeds[name][3] // seeds[name][6]

        self.assertEqual(unit("하급 제련석 꾸러미"), 120)
        self.assertEqual(unit("중급 제련석 꾸러미"), 600)
        self.assertEqual(unit("상급 제련석 꾸러미"), 1_800)
        self.assertEqual(unit("중급 마시멜로 꾸러미"), 250)
        self.assertEqual(unit("상급 마시멜로 꾸러미"), 1_200)
        self.assertEqual(unit("중급 마시멜로 솜꽃"), 90)
        self.assertEqual(unit("상급 마시멜로 솜꽃"), 360)

    def test_crayon_and_marshmallow_pacing(self) -> None:
        crayon_hour = _per_hour(economy.DUNGEON_BY_KEY["getchu"].per_tick)
        board = sum(economy.board_node_cost(node) for node in economy.BOARD_NODES)
        # 방치 기준 보드 완성까지 4.6시간, 하루 2시간이면 3일.
        self.assertEqual(board * 60 // crayon_hour, 276)
        self.assertEqual(math.ceil(board / (crayon_hour * 2)), 3)
        marshmallow_hour = _per_hour(economy.DUNGEON_BY_KEY["sugarfree"].per_tick)
        self.assertEqual(math.ceil(990 / (marshmallow_hour * 2)), 28)

    def test_stone_tiers_have_dungeon_sources(self) -> None:
        """중·상급 제련석도 던전에서 나와, 수급이 상점에만 몰리지 않는다."""
        tiers = {
            economy.DUNGEON_BY_KEY[key].currency
            for key in ("forge", "drill_mid", "drill_high")
        }
        self.assertEqual(
            tiers, {"refine_stone", "refine_stone_mid", "refine_stone_high"}
        )
        high_hour = _per_hour(economy.DUNGEON_BY_KEY["drill_high"].per_tick)
        self.assertEqual(high_hour, 6)
        gold_hour = _per_hour(economy.DUNGEON_BY_KEY["gta"].per_tick)
        # 방치·하루 2시간 모두 제련석이 골드 병목보다 먼저 막히지 않는다.
        self.assertEqual(math.ceil(612 / (high_hour * 24)), 5)
        self.assertEqual(math.ceil(612 / (high_hour * 2)), 51)
        self.assertLess(
            math.ceil(612 / (high_hour * 2)),
            math.ceil(1_800_000 / (gold_hour * 2)),
        )

    def test_stones_are_gated_by_gold_not_supply(self) -> None:
        """상급 제련석은 상점만 주지만, 골드 병목(장비 랭크업 총액)보다 짧아야 한다."""
        gold_day = _per_hour(economy.DUNGEON_BY_KEY["gta"].per_tick) * 24
        high_unit_gold = next(
            row for row in db.SHOP_SEED if row[0] == "상급 제련석 꾸러미"
        )
        stone_days = math.ceil(612 * (high_unit_gold[3] // high_unit_gold[6]) / gold_day)
        gear_gold = sum(
            economy.gear_rank_up_cost(rank)["gold"]
            for rank in range(1, economy.MAX_GEAR_RANK)
        )
        self.assertEqual(stone_days, 51)
        self.assertEqual(gear_gold, 1_800_000)
        gear_days = math.ceil(gear_gold / gold_day)
        self.assertEqual(gear_days, 84)
        self.assertLess(stone_days, gear_days)


class MarshmallowSupplyTest(unittest.TestCase):
    """중급·상급 마시멜로 수급 경로별 소요와, 등급 던전·교환을 두지 않는 근거."""

    def test_shop_and_pollen_routes(self) -> None:
        seeds = {row[0]: row for row in (*db.SHOP_SEED, *db.POLLEN_SHOP_SEED)}
        mid = seeds["중급 마시멜로 꾸러미"]
        high = seeds["상급 마시멜로 꾸러미"]
        mid_pollen = seeds["중급 마시멜로 솜꽃"]
        high_pollen = seeds["상급 마시멜로 솜꽃"]
        gold_hour = _per_hour(economy.DUNGEON_BY_KEY["gta"].per_tick)

        # 골드 경로: 중급 300개 75,000골드(방치 3.5일), 상급 180개 216,000골드(10일).
        mid_gold = 300 * (mid[3] // mid[6])
        high_gold = 180 * (high[3] // high[6])
        self.assertEqual((mid_gold, high_gold), (75_000, 216_000))
        self.assertEqual(math.ceil(mid_gold / (gold_hour * 24)), 4)
        self.assertEqual(math.ceil(high_gold / (gold_hour * 24)), 10)

        # 꽃가루 경로: 솜밭 1수확(8시간, 2,200꽃가루)으로 13·30수확.
        crop = economy.GARDEN_BY_KEY["marshmallow"]
        self.assertEqual(crop.yield_amount, 2_200)
        mid_pollen_need = 300 * (mid_pollen[3] // mid_pollen[6])
        high_pollen_need = 180 * (high_pollen[3] // high_pollen[6])
        self.assertEqual((mid_pollen_need, high_pollen_need), (27_000, 64_800))
        mid_harvests = math.ceil(mid_pollen_need / crop.yield_amount)
        high_harvests = math.ceil(high_pollen_need / crop.yield_amount)
        self.assertEqual((mid_harvests, high_harvests), (13, 30))
        self.assertEqual(mid_harvests * crop.grow_seconds // 3600, 104)
        self.assertEqual(high_harvests * crop.grow_seconds // 3600, 240)

    def test_low_tier_is_the_bottleneck(self) -> None:
        sugar_hour = _per_hour(economy.DUNGEON_BY_KEY["sugarfree"].per_tick)
        self.assertEqual(sugar_hour, 18)
        self.assertEqual(math.ceil(990 / (sugar_hour * 24)), 3)
        self.assertEqual(math.ceil(990 / (sugar_hour * 2)), 28)

    def test_exchange_would_worsen_the_low_tier(self) -> None:
        """하급 3:1 교환으로 중·상급을 만들면 하급 소요가 990 → 3,510으로 늘아난다."""
        mid_from_low = 300 * 3
        high_from_mid = 180 * 3
        low_from_high = high_from_mid * 3
        total_low = 990 + mid_from_low + low_from_high
        self.assertEqual((mid_from_low, high_from_mid, total_low), (900, 540, 3_510))
        sugar_hour = _per_hour(economy.DUNGEON_BY_KEY["sugarfree"].per_tick)
        self.assertEqual(math.ceil(total_low / (sugar_hour * 24)), 9)
        self.assertEqual(math.ceil(total_low / (sugar_hour * 2)), 98)

    def test_tier_dungeons_would_trivialize_the_shop(self) -> None:
        """제련석처럼 2/1 지급으로 등급 던전을 두면 중·상급이 하루 만에 끝나 상점이 무의미해진다."""
        mid_hour, high_hour = 12, 6
        self.assertEqual(math.ceil(300 / (mid_hour * 24)), 2)
        self.assertEqual(math.ceil(180 / (high_hour * 24)), 2)
        self.assertLess(math.ceil(180 / (high_hour * 24)), 10)
        currencies = {dungeon.currency for dungeon in economy.DUNGEONS}
        self.assertNotIn("marshmallow_mid", currencies)
        self.assertNotIn("marshmallow_high", currencies)


if __name__ == "__main__":
    unittest.main()
