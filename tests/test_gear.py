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
        self.assertGreater(
            self.catalog.power_for_rank(13), self.catalog.power_for_rank(11)
        )

    def test_six_slots_sum_to_rank_power(self) -> None:
        self.assertEqual(gear.GEAR_SLOT_COUNT, 6)
        for rank in (1, 5, 11, 13):
            total = sum(
                self.catalog.slot_power(rank, slot)
                for slot in range(1, gear.GEAR_SLOT_COUNT + 1)
            )
            self.assertEqual(total, self.catalog.power_for_rank(rank))

    def test_slot_enhancement_increases_power(self) -> None:
        base = self.catalog.slot_power(4, 1)
        self.assertGreater(self.catalog.slot_power(4, 1, 5), base)
        self.assertEqual(
            gear.gear_power(4, {1: 1}),
            self.catalog.power_for_rank(4) - base + self.catalog.slot_power(4, 1, 1),
        )

    def test_slot_labels_follow_item_types(self) -> None:
        self.assertEqual(gear.slot_type_name(8, 1), "무기")
        self.assertEqual(gear.slot_type_name(8, 5), "장신구")
        self.assertEqual(gear.slot_label(8, 2), "2부위 · 방어구")


if __name__ == "__main__":
    unittest.main()
