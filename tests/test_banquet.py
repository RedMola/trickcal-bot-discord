import unittest

import economy


class BanquetRulesTest(unittest.TestCase):
    def test_dishes_defined(self) -> None:
        self.assertEqual(len(economy.DISHES), 3)
        for dish in economy.DISHES:
            self.assertGreater(dish.affinity, 0)
            self.assertTrue(dish.costs)
            for currency, amount in dish.costs.items():
                self.assertIn(currency, economy.CURRENCIES)
                self.assertGreater(amount, 0)
        self.assertEqual(economy.DISH_BY_KEY["cookie"].affinity, 25)

    def test_affinity_levels(self) -> None:
        self.assertEqual(economy.affinity_level(0), 1)
        self.assertEqual(economy.affinity_level(249), 1)
        self.assertEqual(economy.affinity_level(250), 2)
        self.assertEqual(economy.affinity_level(999), 4)
        self.assertEqual(economy.affinity_level(economy.AFFINITY_MAX), 5)
        self.assertEqual(economy.affinity_level(5000), 5)

    def test_affinity_progress_and_rewards(self) -> None:
        self.assertEqual(economy.affinity_progress(0), (0, 250))
        self.assertEqual(economy.affinity_progress(300), (50, 250))
        self.assertEqual(economy.affinity_progress(1000), (1000, 1000))
        self.assertEqual(economy.affinity_reward(1), {})
        self.assertEqual(economy.affinity_reward(2), {"macaron": 200})
        self.assertEqual(economy.affinity_reward(5), {"eleif": 2})


if __name__ == "__main__":
    unittest.main()
