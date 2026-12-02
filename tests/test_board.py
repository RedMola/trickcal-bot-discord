import pathlib
import tempfile
import unittest

import economy
from db import BoardTicketMissing, Database, InsufficientFunds


class BoardRulesTest(unittest.TestCase):
    def test_tiles_cover_board(self) -> None:
        self.assertEqual(len(economy.BOARD_TILES), economy.BOARD_SIZE)
        self.assertEqual(
            [tile.index for tile in economy.BOARD_TILES], list(range(economy.BOARD_SIZE))
        )
        for tile in economy.BOARD_TILES:
            if tile.kind == "currency":
                self.assertIn(tile.currency, economy.CURRENCIES)
                self.assertGreater(tile.amount, 0)
        self.assertEqual(economy.board_tile(0).kind, "start")
        self.assertEqual(economy.board_tile(economy.BOARD_SIZE + 3).index, 3)

    def test_move_wraps_and_counts_laps(self) -> None:
        self.assertEqual(economy.board_move(0, 3), (3, 0))
        self.assertEqual(economy.board_move(10, 3), (1, 1))
        self.assertEqual(economy.board_move(11, 12), (11, 1))
        self.assertEqual(economy.board_move(5, 0), (5, 0))


class BoardDatabaseTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.directory = pathlib.Path(tempfile.mkdtemp(prefix="trickcal-board-"))
        self.db = Database(self.directory / "bot.db")
        await self.db.connect()

    async def asyncTearDown(self) -> None:
        await self.db.close()

    async def _set_position(self, position: int) -> None:
        self.db.conn.execute("UPDATE boards SET position = ? WHERE user_id = 1", (position,))

    async def test_buy_ticket_spends_crayons(self) -> None:
        state = await self.db.board_state(1)
        self.assertEqual(state["tickets"], 0)
        await self.db.add_currency(1, "crayon", 500)
        before = (await self.db.get_user(1))["crayon"]
        state = await self.db.buy_board_ticket(1, 2)
        self.assertEqual(state["tickets"], 2)
        user = await self.db.get_user(1)
        self.assertEqual(
            user["crayon"], before - economy.BOARD_ENTRY_COST["crayon"] * 2
        )

    async def test_buy_ticket_without_crayons(self) -> None:
        user = await self.db.get_user(1)
        await self.db.revoke_currency(1, "crayon", user["crayon"], 0, "drain")
        with self.assertRaises(InsufficientFunds):
            await self.db.buy_board_ticket(1, 1)

    async def test_roll_requires_ticket(self) -> None:
        with self.assertRaises(BoardTicketMissing):
            await self.db.roll_board(1, rng=lambda: 1)

    async def test_roll_grants_tile_reward(self) -> None:
        await self.db.buy_board_ticket(1, 1, unlimited=True)
        result = await self.db.roll_board(1, rng=lambda: 2)
        self.assertEqual(result["roll"], 2)
        self.assertEqual(result["position"], 2)
        self.assertEqual(result["state"]["tickets"], 0)
        tile = economy.board_tile(2)
        user = await self.db.get_user(1)
        self.assertEqual(
            user[tile.currency], economy.STARTING_BALANCE[tile.currency] + tile.amount
        )

    async def test_roll_counts_lap_reward(self) -> None:
        await self.db.buy_board_ticket(1, 1, unlimited=True)
        await self._set_position(10)
        result = await self.db.roll_board(1, rng=lambda: 3)
        self.assertEqual(result["position"], 1)
        self.assertEqual(result["laps"], 1)
        self.assertEqual(result["lap_rewards"], economy.BOARD_LAP_REWARD)
        user = await self.db.get_user(1)
        self.assertEqual(
            user["gold"], economy.STARTING_BALANCE["gold"] + economy.BOARD_LAP_REWARD["gold"]
        )
        self.assertEqual(user["crayon"], economy.STARTING_BALANCE["crayon"] + economy.BOARD_LAP_REWARD["crayon"])
        self.assertEqual(user["macaron"], economy.board_tile(1).amount)

    async def test_dish_tile_gives_dish(self) -> None:
        await self.db.buy_board_ticket(1, 1, unlimited=True)
        await self._set_position(7)
        result = await self.db.roll_board(1, rng=lambda: 1)
        self.assertEqual(result["position"], 8)
        self.assertIn(result["dish_key"], economy.DISH_BY_KEY)
        self.assertEqual(await self.db.dish_stock(1), {result["dish_key"]: 1})

    async def test_move_tile_hops_forward(self) -> None:
        await self.db.buy_board_ticket(1, 1, unlimited=True)
        await self._set_position(4)
        result = await self.db.roll_board(1, rng=lambda: 1)
        self.assertEqual(result["position"], 7)
        self.assertEqual(result["tile_rewards"], {"gold": 800})


if __name__ == "__main__":
    unittest.main()
