import unittest
from types import SimpleNamespace

import access


def fake_user(*, manage_guild: bool = False, administrator: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        guild_permissions=SimpleNamespace(
            manage_guild=manage_guild, administrator=administrator
        )
    )


class PermissionTest(unittest.TestCase):
    def test_manager_spends_free_but_cannot_mint(self) -> None:
        manager = fake_user(manage_guild=True)
        self.assertTrue(access.has_unlimited_currency(manager))
        self.assertFalse(access.has_unlimited_transfer(manager))

    def test_admin_can_mint(self) -> None:
        admin = fake_user(manage_guild=True, administrator=True)
        self.assertTrue(access.has_unlimited_currency(admin))
        self.assertTrue(access.has_unlimited_transfer(admin))

    def test_regular_member_and_dm(self) -> None:
        member = fake_user()
        self.assertFalse(access.has_unlimited_currency(member))
        self.assertFalse(access.has_unlimited_transfer(member))
        self.assertFalse(access.has_unlimited_currency(SimpleNamespace()))
        self.assertFalse(access.has_unlimited_transfer(SimpleNamespace()))


if __name__ == "__main__":
    unittest.main()
