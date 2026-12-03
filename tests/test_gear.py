import unittest

import gear


class GearCatalogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = gear.GearCatalog.load()

    def test_catalog_is_loaded(self) -> None:
        self.assertGreaterEqual(len(self.catalog.apostles), 100)
        self.assertGreaterEqual(len(self.catalog.items), 500)

    def test_find_apostle_and_rank_gear(self) -> None:
        apostle = self.catalog.find_apostle("시온")
        self.assertIsNotNone(apostle)
        rank, refs = self.catalog.rank_row(apostle, 4)
        self.assertEqual(rank, 4)
        self.assertEqual(len(refs), 6)
        names = [self.catalog.item(ref)["name"] for ref in refs]
        self.assertIn("하이킹 손전등", names)

    def test_search_by_name_rank_and_slot(self) -> None:
        results = self.catalog.search("하이킹 손전등", rank=4, slot="weapon")
        self.assertEqual(len(results), 1)
        item = results[0]
        self.assertEqual(item["name"], "하이킹 손전등")
        self.assertEqual(item["rank"], 4)
        self.assertIn("물리 공격력", self.catalog.stats_text(item))

    def test_search_has_no_false_positive(self) -> None:
        self.assertEqual(self.catalog.search("존재하지 않는 장비"), [])

    def test_rank_power_increases(self) -> None:
        powers = [self.catalog.power_for_rank(rank) for rank in range(1, gear.MAX_RANK + 1)]
        self.assertGreater(powers[0], 0)
        self.assertEqual(powers, sorted(powers))
        self.assertGreater(powers[-1], powers[0])


if __name__ == "__main__":
    unittest.main()
