import unittest

import economy


class DungeonRulesTest(unittest.TestCase):
    def test_dungeon_definitions(self) -> None:
        self.assertEqual(
            [dungeon.name for dungeon in economy.DUNGEONS],
            [
                "비밀의 베이커리",
                "GTA",
                "겟츄크레용",
                "클론 팩토리",
                "슈가 프리",
                "장비 제련소",
                "단기 속성반 (중급)",
                "단기 속성반 (상급)",
                "세계수 굴착기지",
            ],
        )
        for dungeon in economy.DUNGEONS:
            self.assertIn(dungeon.currency, economy.CURRENCIES)
            self.assertGreater(dungeon.per_tick, 0)
        self.assertEqual(economy.DUNGEONS[0].currency, "macaron")
        self.assertEqual(economy.DUNGEONS[1].currency, "gold")
        self.assertEqual(economy.DUNGEONS[2].currency, "crayon")
        self.assertEqual(economy.DUNGEONS[3].currency, "apostle")
        self.assertEqual(economy.DUNGEONS[4].currency, "marshmallow")
        self.assertEqual(economy.DUNGEONS[5].currency, "refine_stone")
        self.assertEqual(economy.DUNGEONS[6].currency, "refine_stone_mid")
        self.assertEqual(economy.DUNGEONS[7].currency, "refine_stone_high")
        self.assertEqual(economy.DUNGEONS[8].currency, "light")

    def test_reward_only_after_full_tick(self) -> None:
        tick = economy.DUNGEON_TICK_SECONDS
        self.assertEqual(economy.dungeon_reward(0, 5), (0, 0))
        self.assertEqual(economy.dungeon_reward(tick - 1, 5), (0, tick - 1))
        self.assertEqual(economy.dungeon_reward(tick, 5), (5, 0))

    def test_reward_accumulates(self) -> None:
        tick = economy.DUNGEON_TICK_SECONDS
        amount, remainder = economy.dungeon_reward(tick * 3 + 30, 5)
        self.assertEqual(amount, 15)
        self.assertEqual(remainder, 30)

    def test_entry_reward_rules(self) -> None:
        self.assertEqual(economy.DUNGEON_ENTRY_CURRENCY, "eleif")
        self.assertEqual(economy.DUNGEON_ENTRY_AMOUNT, 10)
        self.assertEqual(economy.DUNGEON_ENTRY_COOLDOWN_SECONDS, 3600)


if __name__ == "__main__":
    unittest.main()
