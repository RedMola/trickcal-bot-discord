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
        self.assertEqual(economy.breakthrough_cost(1), {"gold": 500, "crayon": 50})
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
        self.assertEqual(economy.level_up_rewards(2), {"gold": 150})
        self.assertEqual(
            economy.level_up_rewards(10), {"gold": 350, "eleif": 1, "macaron": 10}
        )
        self.assertEqual(
            economy.level_up_rewards(15),
            {"gold": 475, "eleif": 1, "crayon": 20},
        )
        self.assertNotIn("pollen", economy.level_up_rewards(5))
        self.assertEqual(
            economy.level_up_rewards_between(1, 3),
            {"gold": 150 + 175},
        )


class CombatPowerTest(unittest.TestCase):
    def test_combat_power_breakdown(self) -> None:
        self.assertEqual(economy.level_power(10), 1000)
        self.assertEqual(economy.skill_power(3), 750)
        self.assertEqual(economy.combat_power(10, 3, 500, 1200), 3450)

    def test_gear_upgrade_cost(self) -> None:
        self.assertEqual(economy.gear_upgrade_cost(1), {"gold": 1000, "crayon": 100})
        self.assertEqual(
            economy.gear_upgrade_cost(economy.MAX_GEAR_RANK - 1),
            {"gold": 10000, "crayon": 1000},
        )


class SkillRulesTest(unittest.TestCase):
    def test_skill_cost(self) -> None:
        self.assertEqual(economy.skill_cost(1), {"marshmallow": 5})
        self.assertEqual(economy.skill_cost(9), {"marshmallow": 45})
        total = sum(economy.skill_cost(level)["marshmallow"] for level in range(1, 10))
        self.assertEqual(total, 225)

    def test_skill_bonus(self) -> None:
        self.assertEqual(economy.skill_bonus_pct(1), 0)
        self.assertEqual(economy.skill_bonus_pct(5), 12)
        self.assertEqual(economy.skill_bonus_pct(10), 27)
        self.assertEqual(economy.skill_bonus_pct(99), 27)

    def test_apply_skill_bonus(self) -> None:
        self.assertEqual(economy.apply_skill_bonus(0, 10), 0)
        self.assertEqual(economy.apply_skill_bonus(10, 1), 10)
        self.assertEqual(economy.apply_skill_bonus(10, 10), 12)
        self.assertEqual(economy.apply_skill_bonus(25, 6), 28)


if __name__ == "__main__":
    unittest.main()
