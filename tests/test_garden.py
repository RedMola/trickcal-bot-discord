import unittest

import economy


class GardenRulesTest(unittest.TestCase):
    def test_crops_defined(self) -> None:
        self.assertEqual(len(economy.GARDEN_CROPS), 4)
        for crop in economy.GARDEN_CROPS:
            self.assertIn(crop.currency, economy.CURRENCIES)
            self.assertGreater(crop.seed_cost, 0)
            self.assertGreater(crop.grow_seconds, 0)
            self.assertGreater(crop.yield_amount, 0)
            self.assertTrue(0 <= crop.lucky_chance < 1)
        self.assertEqual(economy.GARDEN_BY_KEY["moka"].currency, "macaron")
        self.assertEqual(economy.GARDEN_BY_KEY["gold"].currency, "gold")
        self.assertEqual(economy.GARDEN_BY_KEY["marshmallow"].currency, "marshmallow")

    def test_growth_timing(self) -> None:
        crop = economy.GARDEN_BY_KEY["moka"]
        planted = 1_000
        self.assertEqual(economy.crop_ready_at(crop, planted), planted + crop.grow_seconds)
        self.assertEqual(economy.crop_remaining(crop, planted, planted), crop.grow_seconds)
        self.assertEqual(economy.crop_remaining(crop, planted, planted + crop.grow_seconds), 0)
        self.assertFalse(economy.crop_is_ready(crop, planted, planted + crop.grow_seconds - 1))
        self.assertTrue(economy.crop_is_ready(crop, planted, planted + crop.grow_seconds))
        self.assertEqual(economy.crop_remaining(crop, planted, planted + 10**6), 0)

    def test_harvest_amounts(self) -> None:
        crop = economy.GARDEN_BY_KEY["moka"]
        self.assertEqual(economy.crop_harvest(crop, 0.5), (crop.yield_amount, False))
        amount, lucky = economy.crop_harvest(crop, 0.0)
        self.assertTrue(lucky)
        self.assertEqual(amount, crop.yield_amount * economy.GARDEN_LUCKY_MULTIPLIER)
        self.assertEqual(economy.GARDEN_SLOTS, 4)


if __name__ == "__main__":
    unittest.main()
