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

    def test_needs_sync_detects_missing_role(self) -> None:
        self.assertTrue(roles.needs_sync(["운영진"], 3))
        self.assertFalse(roles.needs_sync(["운영진", "3성"], 3))
        self.assertTrue(roles.needs_sync(["3성", "2성"], 3))

    def test_stale_roles_drops_previous_stars(self) -> None:
        self.assertEqual(roles.stale_star_roles(["2성", "운영진", "3성"], 4), ["2성", "3성"])

    def test_stale_roles_keeps_target_and_unrelated(self) -> None:
        self.assertEqual(roles.stale_star_roles(["운영진", "5성"], 5), [])

    def test_stale_roles_from_empty(self) -> None:
        self.assertEqual(roles.stale_star_roles([], 1), [])


if __name__ == "__main__":
    unittest.main()
