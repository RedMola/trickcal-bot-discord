import pathlib
import tempfile
import unittest

import economy
from db import (
    BoardComplete,
    BoardGateLocked,
    BoardGateStarLocked,
    Database,
    InsufficientFunds,
)


class BoardRulesTest(unittest.TestCase):
    def test_nodes_cover_three_gates(self) -> None:
        self.assertEqual(economy.BOARD_MAX_GATE, 3)
        self.assertEqual(len(economy.BOARD_NODES), 24)
        self.assertEqual(len(economy.BOARD_BY_KEY), 24)
        for gate in range(1, economy.BOARD_MAX_GATE + 1):
            nodes = economy.board_nodes(gate)
            self.assertEqual([node.index for node in nodes], list(range(1, 9)))
            for node in nodes:
                self.assertIn(node.stat, economy.BOARD_STATS)
                self.assertIn(node.grade, economy.BOARD_GRADE_NAMES)

    def test_four_grades(self) -> None:
        self.assertEqual(
            list(economy.BOARD_GRADE_NAMES.values()),
            ["하급", "중급", "상급", "최상급"],
        )
        self.assertEqual(economy.BOARD_CURRENCY, "crayon")

    def test_cost_scales_by_gate(self) -> None:
        # 공개된 실제 값: 상급 3/6/9, 최상급 2/4/6.
        self.assertEqual(economy.board_node_cost(economy.BOARD_BY_KEY["g1-1"]), 1)
        self.assertEqual(economy.board_node_cost(economy.BOARD_BY_KEY["g1-5"]), 3)
        self.assertEqual(economy.board_node_cost(economy.BOARD_BY_KEY["g2-1"]), 2)
        self.assertEqual(economy.board_node_cost(economy.BOARD_BY_KEY["g2-3"]), 6)
        self.assertEqual(economy.board_node_cost(economy.BOARD_BY_KEY["g3-8"]), 6)
        self.assertEqual(economy.board_node_cost(economy.BOARD_BY_KEY["g3-5"]), 9)

    def test_totals_own_and_shared(self) -> None:
        totals = economy.board_totals({"g1-1", "g1-5"}, {"g1-5", "g2-6"})
        self.assertEqual(totals["crit"]["flat"], 16)
        self.assertEqual(totals["attack"]["flat"], 6)
        self.assertEqual(totals["crit"]["total"], 16)
        self.assertEqual(economy.board_power(totals), 22)

    def test_special_counts_as_percent(self) -> None:
        totals = economy.board_totals({"g1-1", "g1-8"}, set())
        self.assertEqual(totals["crit_dmg_res"]["pct"], 8)
        self.assertEqual(totals["crit"]["total"], 8)
        self.assertEqual(economy.board_power(totals), 8)

    def test_bonus_from_power(self) -> None:
        self.assertEqual(economy.board_bonus_pct(0), 0)
        self.assertEqual(economy.board_bonus_pct(9), 0)
        self.assertEqual(economy.board_bonus_pct(55), 5)
        self.assertEqual(economy.board_bonus_pct(10_000), economy.BOARD_BONUS_CAP_PCT)
        self.assertEqual(economy.apply_board_bonus(100, 55), 105)
        self.assertEqual(economy.apply_board_bonus(0, 55), 0)

    def test_special_applies_to_other_characters(self) -> None:
        totals = economy.board_totals(set(), {"g1-8"})
        self.assertEqual(totals["crit_dmg_res"]["pct"], 8)


class BoardDatabaseTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.directory = pathlib.Path(tempfile.mkdtemp(prefix="trickcal-board-"))
        self.db = Database(self.directory / "bot.db")
        await self.db.connect()

    async def asyncTearDown(self) -> None:
        await self.db.close()

    async def test_initial_state(self) -> None:
        state = await self.db.board_state(1)
        self.assertEqual(state["gate"], 1)
        self.assertEqual(state["gate_painted"], 0)
        self.assertEqual(state["gate_total"], 8)
        self.assertEqual(state["next"].key, "g1-1")
        self.assertEqual(state["next_cost"], 1)
        self.assertEqual(state["power"], 0)

    async def test_paint_spends_crayons_and_advances(self) -> None:
        await self.db.add_currency(1, "crayon", 100)
        before = (await self.db.get_user(1))["crayon"]
        state, node = await self.db.paint_board(1)
        self.assertEqual(node.key, "g1-1")
        self.assertEqual(state["next"].key, "g1-2")
        self.assertEqual(state["gate_painted"], 1)
        self.assertEqual((await self.db.get_user(1))["crayon"], before - 1)
        self.assertEqual(state["stats"]["crit"]["total"], 8)

    async def test_paint_without_crayons(self) -> None:
        user = await self.db.get_user(1)
        await self.db.revoke_currency(1, "crayon", user["crayon"], 0, "drain")
        with self.assertRaises(InsufficientFunds):
            await self.db.paint_board(1)

    async def test_gate_locked_until_complete(self) -> None:
        with self.assertRaises(BoardGateLocked):
            await self.db.open_board_gate(1, unlimited=True)

    async def test_gate_requires_star(self) -> None:
        for _ in range(8):
            await self.db.paint_board(1, unlimited=True)
        with self.assertRaises(BoardGateStarLocked):
            await self.db.open_board_gate(1, unlimited=True)

    async def test_open_gate_after_painting(self) -> None:
        for _ in range(8):
            await self.db.paint_board(1, unlimited=True)
        self.db.conn.execute("UPDATE characters SET star = 3 WHERE user_id = 1")
        self.db.conn.commit()
        state = await self.db.board_state(1)
        self.assertTrue(state["gate_complete"])
        with self.assertRaises(BoardComplete):
            await self.db.paint_board(1)
        state, gate, cost = await self.db.open_board_gate(1, unlimited=True)
        self.assertEqual(gate, 2)
        self.assertEqual(cost, economy.BOARD_GATE_COSTS[2])
        self.assertEqual(cost, {"common_cert": 5})
        self.assertEqual(state["gate"], 2)
        self.assertEqual(state["next"].key, "g2-1")
        self.assertEqual(state["next_cost"], 2)

    async def test_board_power_matches_state(self) -> None:
        for _ in range(3):
            await self.db.paint_board(1, unlimited=True)
        state = await self.db.board_state(1)
        self.assertGreater(state["power"], 0)
        self.assertEqual(await self.db.board_power(1), state["power"])

    async def test_garden_harvest_gets_board_bonus(self) -> None:
        for _ in range(5):
            await self.db.paint_board(1, unlimited=True)
        power = await self.db.board_power(1)
        bonus = economy.board_bonus_pct(power)
        self.assertGreater(bonus, 0)
        await self.db.add_currency(1, "gold", 1000)
        await self.db.plant_crop(1, "moka")
        self.db.conn.execute("UPDATE garden_plots SET planted_at = 0 WHERE user_id = 1")
        harvested = await self.db.harvest_garden(1, rng=lambda: 0.5)
        self.assertEqual(len(harvested), 1)
        crop = economy.GARDEN_BY_KEY["moka"]
        self.assertEqual(
            harvested[0]["amount"], economy.apply_board_bonus(crop.yield_amount, power)
        )
        self.assertEqual(harvested[0]["bonus"], bonus)

    async def test_board_ranking(self) -> None:
        for _ in range(5):
            await self.db.paint_board(1, unlimited=True)
        for _ in range(2):
            await self.db.paint_board(2, unlimited=True)
        rows = await self.db.board_ranking(10)
        self.assertEqual([row["user_id"] for row in rows], [1, 2])
        self.assertGreater(rows[0]["power"], rows[1]["power"])
        self.assertEqual(rows[0]["painted"], 5)
        self.assertEqual(rows[0]["gate"], 1)
        me = await self.db.board_rank(2)
        self.assertEqual(me["rank"], 2)
        self.assertEqual(me["total"], 2)
        outsider = await self.db.board_rank(99)
        self.assertIsNone(outsider["rank"])
        self.assertEqual((await self.db.board_ranking(1))[0]["user_id"], 1)
        profile = await self.db.get_profile(2)
        self.assertEqual(profile["board_rank"]["rank"], 2)
        self.assertEqual((await self.db.get_profile(99))["board_rank"]["rank"], None)

    async def test_shared_grades_apply_to_other_characters(self) -> None:
        for _ in range(5):
            await self.db.paint_board(1, unlimited=True)
        self.db.conn.execute("INSERT INTO characters (user_id, name) VALUES (1, '둘째')")
        second = self.db.conn.execute(
            "SELECT id FROM characters WHERE user_id = 1 ORDER BY id DESC LIMIT 1"
        ).fetchone()["id"]
        await self.db.set_active_character(1, second)
        state = await self.db.board_state(1)
        self.assertEqual(state["character"]["name"], "둘째")
        self.assertEqual(state["stats"]["crit"]["total"], 8)
        self.assertEqual(state["stats"]["hp"]["total"], 0)


if __name__ == "__main__":
    unittest.main()
