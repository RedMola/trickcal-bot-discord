import unittest

import roles


class StarRoleTest(unittest.TestCase):
    def test_role_names_cover_one_to_five(self) -> None:
        self.assertEqual(
            [roles.star_role_name(star) for star in (1, 2, 3, 4, 5)],
            ["1성", "2성", "3성", "4성", "5성"],
        )
        with self.assertRaises(ValueError):
            roles.star_role_name(6)

    def test_plan_swaps_previous_star_role(self) -> None:
        remove, target = roles.plan_star_roles(["2성", "운영진", "3성"], 4)
        self.assertEqual(target, "4성")
        self.assertEqual(sorted(remove), ["2성", "3성"])

    def test_plan_keeps_unrelated_roles(self) -> None:
        remove, target = roles.plan_star_roles(["운영진", "5성"], 5)
        self.assertEqual(target, "5성")
        self.assertEqual(remove, [])

    def test_plan_from_empty(self) -> None:
        remove, target = roles.plan_star_roles([], 1)
        self.assertEqual((remove, target), ([], "1성"))


if __name__ == "__main__":
    unittest.main()
