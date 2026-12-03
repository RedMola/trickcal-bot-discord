import unittest
from datetime import datetime, timezone

import economy


class EconomyRulesTest(unittest.TestCase):
    def test_xp_curve(self) -> None:
        self.assertEqual(economy.xp_to_next_level(1), 100)
        self.assertEqual(economy.xp_to_next_level(30), 1260)

    def test_level_caps(self) -> None:
        self.assertEqual(economy.max_level_for_star(1), 30)
        self.assertIsNone(economy.max_level_for_star(5))
        self.assertTrue(economy.is_level_capped(30, 1))
        self.assertFalse(economy.is_level_capped(30, 2))

    def test_apply_xp_levels_up(self) -> None:
        result = economy.apply_xp(1, 0, 1, 100)
        self.assertEqual((result.level, result.xp, result.levels_gained), (2, 0, 1))

    def test_apply_xp_stops_at_cap(self) -> None:
        result = economy.apply_xp(29, 0, 1, 10**6)
        self.assertEqual(result.level, 30)
        self.assertLessEqual(result.xp, economy.xp_to_next_level(30))

    def test_apply_xp_unlimited_at_five_star(self) -> None:
        result = economy.apply_xp(80, 0, 5, 10**6)
        self.assertGreater(result.level, 80)

    def test_breakthrough_costs(self) -> None:
        self.assertEqual(
            economy.breakthrough_cost(1), {"gold": 30_000, "common_cert": 12}
        )
        self.assertEqual(
            economy.breakthrough_cost(2), {"gold": 100_000, "apostle": 20}
        )
        self.assertEqual(
            economy.breakthrough_cost(3), {"gold": 200_000, "apostle": 25}
        )
        self.assertEqual(
            economy.breakthrough_cost(4), {"gold": 500_000, "apostle": 50}
        )
        self.assertIsNone(economy.breakthrough_cost(5))

    def test_aside_cost(self) -> None:
        self.assertEqual(economy.aside_cost(1), 5)
        self.assertEqual(economy.aside_cost(9), 45)

    def test_attendance_rewards(self) -> None:
        self.assertEqual(economy.attendance_rewards(1), {"gold": 200, "crayon": 20})
        self.assertEqual(economy.attendance_rewards(3)["gold"], 300)
        self.assertEqual(economy.attendance_rewards(10)["gold"], 200 + 7 * 50)

    def test_day_key_uses_kst(self) -> None:
        moment = datetime(2026, 1, 1, 16, 0, tzinfo=timezone.utc)
        self.assertEqual(economy.day_key(now=moment), "2026-01-02")


class LevelUpRewardTest(unittest.TestCase):
    def test_level_rewards_milestones(self) -> None:
        self.assertEqual(economy.level_up_rewards(2), {"gold": 70})
        self.assertEqual(
            economy.level_up_rewards(10), {"gold": 150, "eleif": 1, "macaron": 10}
        )
        self.assertEqual(
            economy.level_up_rewards(15),
            {"gold": 200, "eleif": 1, "crayon": 20},
        )
        self.assertNotIn("pollen", economy.level_up_rewards(5))
        self.assertEqual(
            economy.level_up_rewards_between(1, 3),
            {"gold": 70 + 80},
        )


class CombatPowerTest(unittest.TestCase):
    def test_combat_power_breakdown(self) -> None:
        self.assertEqual(economy.level_power(10), 1000)
        self.assertEqual(economy.skill_power(3), 750)
        self.assertEqual(economy.combat_power(10, 3, 500, 1200), 3450)

    def test_gear_enhance_costs(self) -> None:
        self.assertEqual(
            economy.gear_enhance_cost(1, 0), {"gold": 20_000, "refine_stone": 4}
        )
        self.assertEqual(
            economy.gear_enhance_cost(4, economy.MAX_GEAR_ENHANCE - 1),
            {"gold": 100_000, "refine_stone": 20},
        )
        self.assertEqual(
            economy.gear_enhance_cost(5, 0), {"gold": 20_000, "refine_stone_mid": 4}
        )
        self.assertEqual(
            economy.gear_enhance_cost(8, 0),
            {"gold": 20_000, "refine_stone_high": 4},
        )
        self.assertEqual(economy.gear_enhance_refund(1, 5), {"refine_stone": 30})
        self.assertEqual(
            economy.gear_refund_total(1, [5, 1]), {"refine_stone": 32}
        )
        self.assertEqual(economy.MAX_GEAR_ENHANCE, 5)

    def test_gear_rank_level_required(self) -> None:
        self.assertEqual(economy.gear_rank_level_required(1), 0)
        self.assertEqual(economy.gear_rank_level_required(5), 42)
        self.assertEqual(economy.gear_rank_level_required(7), 70)
        self.assertEqual(economy.gear_rank_level_required(10), 112)
        self.assertEqual(economy.gear_rank_level_required(12), 140)
        self.assertEqual(economy.MAX_GEAR_RANK, 13)
        self.assertTrue(economy.gear_rank_level_ok(42, 5))
        self.assertFalse(economy.gear_rank_level_ok(41, 5))

    def test_gear_rank_up_cost(self) -> None:
        self.assertEqual(
            economy.gear_rank_up_cost(1), {"gold": 40_000, "refine_stone": 8}
        )
        self.assertEqual(
            economy.gear_rank_up_cost(7),
            {"gold": 160_000, "refine_stone_high": 32},
        )
        self.assertEqual(
            economy.gear_rank_up_cost(12),
            {"gold": 260_000, "refine_stone_high": 52},
        )


class SkillRulesTest(unittest.TestCase):
    def test_skill_cap_follows_aside(self) -> None:
        self.assertEqual(economy.SKILL_BASE_MAX_LEVEL, 10)
        self.assertEqual(economy.skill_level_cap(1), 10)
        self.assertEqual(economy.skill_level_cap(2), 11)
        self.assertEqual(economy.skill_level_cap(4), 13)
        self.assertEqual(economy.skill_level_cap(10), 13)
        self.assertEqual(economy.skill_required_aside(11), 2)

    def test_skill_cost_table(self) -> None:
        self.assertEqual(
            economy.skill_cost(1), {"marshmallow": 15, "gold": 20_000}
        )
        self.assertEqual(
            economy.skill_cost(4),
            {"marshmallow": 30, "marshmallow_mid": 10, "gold": 20_000},
        )
        self.assertEqual(
            economy.skill_cost(12),
            {
                "marshmallow": 240,
                "marshmallow_mid": 100,
                "marshmallow_high": 70,
                "gold": 200_000,
            },
        )
        self.assertEqual(economy.skill_cost(economy.MAX_SKILL_LEVEL), {})
        total = sum(
            economy.skill_cost(level)["marshmallow"]
            for level in range(1, economy.MAX_SKILL_LEVEL)
        )
        self.assertEqual(total, 990)

    def test_skill_bonus(self) -> None:
        self.assertEqual(economy.MAX_SKILL_LEVEL, 13)
        self.assertEqual(economy.skill_bonus_pct(1), 0)
        self.assertEqual(economy.skill_bonus_pct(5), 12)
        self.assertEqual(economy.skill_bonus_pct(10), 27)
        self.assertEqual(economy.skill_bonus_pct(13), 36)
        self.assertEqual(economy.skill_bonus_pct(99), 36)

    def test_apply_skill_bonus(self) -> None:
        self.assertEqual(economy.apply_skill_bonus(0, 10), 0)
        self.assertEqual(economy.apply_skill_bonus(10, 1), 10)
        self.assertEqual(economy.apply_skill_bonus(10, 10), 12)
        self.assertEqual(economy.apply_skill_bonus(25, 6), 28)

    def test_currency_names_follow_trickcal(self) -> None:
        self.assertEqual(economy.CURRENCY_NAMES["crayon"], "크레파스")
        self.assertEqual(
            economy.CURRENCY_NAMES["common_cert"], "1성 공동 교단 증명서"
        )
        self.assertIn("marshmallow_mid", economy.CURRENCIES)
        self.assertIn("marshmallow_high", economy.CURRENCIES)
        self.assertEqual(
            economy.CURRENCY_NAMES["marshmallow_high"], "상급 마시멜로"
        )


class PlazaRulesTest(unittest.TestCase):
    """모여라 사도(빛나라 사도) 규칙."""

    def test_plaza_currencies(self) -> None:
        self.assertIn("whistle", economy.CURRENCIES)
        self.assertIn("light", economy.CURRENCIES)
        self.assertEqual(economy.CURRENCY_NAMES["whistle"], "호루라기")
        self.assertEqual(economy.CURRENCY_NAMES["light"], "빛")
        self.assertEqual(economy.PLAZA_MAX_LEVEL, 99)

    def test_plaza_level_cost(self) -> None:
        self.assertEqual(economy.plaza_level_cost(0), 2)
        self.assertEqual(economy.plaza_level_cost(12), 26)
        self.assertEqual(
            sum(economy.plaza_level_cost(level) for level in range(3)), 12
        )
        total = sum(
            economy.plaza_level_cost(level)
            for level in range(economy.PLAZA_MAX_LEVEL)
        )
        self.assertEqual(total, 9_900)

    def test_plaza_bonus_and_shining(self) -> None:
        self.assertEqual(economy.plaza_bonus("attack", 3), 6)
        self.assertEqual(economy.plaza_bonus("attack", 3, shining=True), 12)
        self.assertEqual(economy.plaza_bonus("hp", economy.PLAZA_MAX_LEVEL), 990)
        self.assertEqual(economy.plaza_bonus("unknown", 5), 0)
        self.assertEqual(
            economy.plaza_total({"attack": 2, "hp": 1, "crit": 0}, "hp"), 24
        )

    def test_combat_power_includes_plaza(self) -> None:
        base = economy.combat_power(10, 5, 100, 200)
        self.assertEqual(base, 1000 + 1250 + 100 + 200)
        self.assertEqual(economy.combat_power(10, 5, 100, 200, 30), base + 30)


if __name__ == "__main__":
    unittest.main()
