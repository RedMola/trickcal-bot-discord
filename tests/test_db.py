import pathlib
import sqlite3
import tempfile
import unittest

import economy
import gear
from db import (
    AsideLocked,
    GearLevelTooLow,
    AttendanceAlreadyClaimed,
    Database,
    DishMissing,
    GardenFull,
    InsufficientFunds,
    MaxGearEnhanceReached,
    MaxGearRankReached,
    MaxSkillLevelReached,
    PlazaAlreadyShining,
    PlazaMaxLevelReached,
    SkillLevelCapped,
    InvalidTransfer,
    QuestAlreadyClaimed,
    QuestNotCompleted,
    ShopLimitReached,
    UnknownItem,
)


class DatabaseTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.directory = pathlib.Path(tempfile.mkdtemp(prefix="trickcal-test-"))
        self.db = Database(self.directory / "bot.db")
        await self.db.connect()

    async def asyncTearDown(self) -> None:
        await self.db.close()

    async def test_new_profile_defaults(self) -> None:
        profile = await self.db.get_profile(1)
        self.assertEqual(profile["user"]["gold"], economy.STARTING_BALANCE["gold"])
        self.assertEqual(profile["user"]["crayon"], economy.STARTING_BALANCE["crayon"])
        self.assertEqual(profile["character"]["level"], 1)
        self.assertEqual(profile["character"]["star"], 1)
        self.assertEqual(profile["character"]["aside_level"], 1)
        self.assertEqual(profile["character"]["gear_rank"], 1)
        self.assertEqual(len(profile["characters"]), 1)

    async def test_combat_power_and_rank(self) -> None:
        profile = await self.db.get_profile(1)
        expected = (
            economy.level_power(profile["character"]["level"])
            + economy.skill_power(profile["character"]["skill_level"])
            + profile["board_power"]
            + profile["gear_power"]
        )
        self.assertEqual(profile["power"], expected)
        self.assertEqual(profile["combat_rank"]["rank"], 1)
        self.assertEqual(profile["combat_rank"]["total"], 1)

    async def test_new_profile_has_six_gear_slots(self) -> None:
        state = await self.db.gear_state(1)
        self.assertEqual(state["rank"], 1)
        self.assertEqual(len(state["slots"]), 6)
        self.assertEqual([slot["enhance"] for slot in state["slots"]], [0] * 6)
        self.assertEqual(state["power"], gear.gear_power_for_rank(1))
        self.assertEqual(state["slots"][0]["name"], gear.slot_label(1, 1))

    async def test_enhance_gear_spends_stones_and_raises_power(self) -> None:
        await self.db.add_currency(1, "gold", 30_000)
        await self.db.add_currency(1, "refine_stone", 10)
        before = await self.db.get_profile(1)
        state, part, cost = await self.db.enhance_gear(1, 1)
        self.assertEqual(cost, economy.gear_enhance_cost(1, 0))
        self.assertEqual(part["enhance"], 1)
        self.assertEqual(part["power"], gear.slot_power(1, 1, 1))
        self.assertEqual(state["power"], gear.gear_power(1, {1: 1}))
        after = await self.db.get_profile(1)
        self.assertGreater(after["gear_power"], before["gear_power"])
        self.assertEqual(after["user"]["refine_stone"], 10 - cost["refine_stone"])

    async def test_enhance_gear_blocked_at_max(self) -> None:
        await self.db.get_profile(1)
        self.db.conn.execute(
            "UPDATE character_gear SET enhance = ? WHERE character_id = 1",
            (economy.MAX_GEAR_ENHANCE,),
        )
        self.db.conn.commit()
        with self.assertRaises(MaxGearEnhanceReached):
            await self.db.enhance_gear(1, 1)

    async def test_gear_upgrade_increases_power(self) -> None:
        await self.db.add_currency(1, "gold", 200_000)
        await self.db.add_currency(1, "refine_stone", 100)
        before = await self.db.get_profile(1)
        updated, user, cost, refund = await self.db.upgrade_gear(1)
        self.assertEqual(updated["gear_rank"], 2)
        self.assertEqual(cost, economy.gear_rank_up_cost(1))
        self.assertEqual(refund, {})
        self.assertEqual(
            user["gold"], economy.STARTING_BALANCE["gold"] + 200_000 - cost["gold"]
        )
        after = await self.db.get_profile(1)
        self.assertEqual(after["gear_power"], gear.gear_power_for_rank(2))
        self.assertGreater(after["power"], before["power"])

    async def test_gear_rank_up_resets_enhance_and_refunds(self) -> None:
        await self.db.add_currency(1, "gold", 200_000)
        await self.db.add_currency(1, "refine_stone", 100)
        await self.db.enhance_gear(1, 1)
        await self.db.enhance_gear(1, 3)
        spent = economy.gear_enhance_cost(1, 0)["refine_stone"] * 2
        expected_refund = economy.gear_refund_total(1, [1, 1])
        updated, user, cost, refund = await self.db.upgrade_gear(1)
        self.assertEqual(refund, expected_refund)
        self.assertEqual(updated["gear_enhance_total"], 0)
        self.assertEqual(
            user["refine_stone"],
            100 - spent - cost["refine_stone"] + refund["refine_stone"],
        )

    async def test_gear_upgrade_blocked_at_max_rank(self) -> None:
        await self.db.get_profile(1)
        self.db.conn.execute(
            "UPDATE characters SET gear_rank = ? WHERE user_id = 1",
            (economy.MAX_GEAR_RANK,),
        )
        self.db.conn.commit()
        with self.assertRaises(MaxGearRankReached):
            await self.db.upgrade_gear(1)

    async def test_gear_rank_up_gate_can_be_disabled(self) -> None:
        await self.db.get_profile(1)
        self.db.conn.execute(
            "UPDATE characters SET gear_rank = 5 WHERE user_id = 1"
        )
        self.db.conn.commit()
        await self.db.add_currency(1, "gold", 500_000)
        await self.db.add_currency(1, "refine_stone_mid", 100)
        state = await self.db.gear_state(1, level_gate=False)
        self.assertEqual(state["next_rank_level"], 0)
        updated, _user, _cost, _refund = await self.db.upgrade_gear(
            1, level_gate=False
        )
        self.assertEqual(updated["gear_rank"], 6)

    async def test_gear_rank_up_needs_character_level(self) -> None:
        await self.db.get_profile(1)
        self.db.conn.execute(
            "UPDATE characters SET gear_rank = 5 WHERE user_id = 1"
        )
        self.db.conn.commit()
        await self.db.add_currency(1, "gold", 500_000)
        await self.db.add_currency(1, "refine_stone_mid", 100)
        with self.assertRaises(GearLevelTooLow) as caught:
            await self.db.upgrade_gear(1)
        self.assertEqual(caught.exception.required, 42)
        self.assertEqual(caught.exception.level, 1)
        self.db.conn.execute("UPDATE characters SET level = 42 WHERE user_id = 1")
        self.db.conn.commit()
        updated, _user, _cost, _refund = await self.db.upgrade_gear(1)
        self.assertEqual(updated["gear_rank"], 6)

    async def test_combat_leaderboard_orders_by_power(self) -> None:
        await self.db.add_xp(2, 500)
        rows = await self.db.combat_leaderboard(10)
        self.assertEqual(rows[0]["user_id"], 2)
        rank = await self.db.combat_rank(1)
        self.assertEqual(rank["rank"], 2)
        self.assertEqual(rank["total"], 2)

    async def test_rank_refreshes_right_after_growth(self) -> None:
        await self.db.add_xp(1, 500)
        self.assertEqual((await self.db.combat_rank(1))["rank"], 1)
        await self.db.add_xp(2, 5_000)
        self.assertEqual((await self.db.combat_rank(1))["rank"], 2)
        self.assertEqual((await self.db.combat_rank(2))["rank"], 1)

    async def test_add_xp_bumps_chat_quest_in_same_call(self) -> None:
        await self.db.add_xp(1, 10, quest_key="chat")
        quests = {quest["key"]: quest for quest in await self.db.quests(1)}
        self.assertEqual(quests["chat"]["progress"], 1)

    async def test_plaza_level_up_and_shine(self) -> None:
        state = await self.db.plaza_state(1)
        self.assertEqual(state["power"], 0)
        self.assertEqual(state["shining"], None)
        await self.db.add_currency(1, "light", 100)
        state, cost = await self.db.plaza_level_up(1, "attack")
        self.assertEqual(cost, {"light": 10})
        self.assertEqual(state["power"], 2)
        self.assertEqual((await self.db.get_profile(1))["plaza_power"], 2)

        await self.db.add_currency(1, "whistle", 65)
        state, cost = await self.db.plaza_shine(1, "attack")
        self.assertEqual(cost, {"whistle": economy.PLAZA_SHINE_WHISTLE_COST})
        self.assertEqual(state["power"], 4)
        self.assertTrue(state["tracks"][0]["shining"])
        with self.assertRaises(PlazaAlreadyShining):
            await self.db.plaza_shine(1, "attack")
        state, _cost = await self.db.plaza_shine(1, "hp")
        self.assertEqual(state["shining"], "hp")
        self.assertEqual(state["power"], 2)

    async def test_plaza_needs_light_and_respects_max_level(self) -> None:
        with self.assertRaises(InsufficientFunds):
            await self.db.plaza_level_up(1, "attack")
        self.db.conn.execute(
            "INSERT INTO plaza_stats (user_id, stat_key, level) VALUES (1, 'attack', ?)",
            (economy.PLAZA_MAX_LEVEL,),
        )
        self.db.conn.commit()
        with self.assertRaises(PlazaMaxLevelReached):
            await self.db.plaza_level_up(1, "attack")

    async def test_leaderboard_channel_settings(self) -> None:
        await self.db.update_guild_settings(
            1, leaderboard_channel_id=123, leaderboard_message_id=456
        )
        settings = await self.db.get_guild_settings(1)
        self.assertEqual(settings["leaderboard_channel_id"], 123)
        self.assertEqual(settings["leaderboard_message_id"], 456)
        rows = await self.db.leaderboard_channels()
        self.assertEqual(rows, [
            {
                "guild_id": 1,
                "leaderboard_channel_id": 123,
                "leaderboard_message_id": 456,
            }
        ])

    async def test_currency_and_ledger(self) -> None:
        await self.db.add_currency(1, "gold", 250, detail="test")
        entries = await self.db.history(1, 5)
        self.assertEqual(entries[0]["kind"], "grant")
        self.assertEqual(entries[0]["currency"], "gold")
        self.assertEqual(entries[0]["amount"], 250)
        with self.assertRaises(ValueError):
            await self.db.add_currency(1, "ruby", 1, detail="nope")

    async def test_revoke_never_goes_negative(self) -> None:
        with self.assertRaises(InsufficientFunds):
            await self.db.revoke_currency(1, "gold", 10**9, 99, "test")

    async def test_xp_and_level_cap(self) -> None:
        character, gained, rewards = await self.db.add_xp(1, 10**6)
        self.assertEqual(character["level"], economy.max_level_for_star(1))
        self.assertGreater(gained, 0)
        expected = economy.level_up_rewards_between(1, character["level"])
        self.assertEqual(rewards, expected)
        self.assertGreater((await self.db.get_user(1))["gold"], economy.STARTING_BALANCE["gold"])

    async def test_breakthrough_then_more_levels(self) -> None:
        await self.db.add_currency(1, "gold", 10**6)
        await self.db.add_currency(1, "common_cert", 12)
        await self.db.add_xp(1, 10**6)
        first, user = await self.db.breakthrough(1)
        self.assertEqual(first["star"], 2)
        level_gold = economy.level_up_rewards_between(1, first["level"])["gold"]
        self.assertEqual(
            user["gold"],
            economy.STARTING_BALANCE["gold"]
            + 10**6
            + level_gold
            - economy.breakthrough_cost(1)["gold"],
        )
        second, _, _ = await self.db.add_xp(1, 5000)
        self.assertGreater(second["level"], 1, "돌파 후에는 레벨이 더 오를 수 있어야 한다")

    async def test_breakthrough_blocked_without_funds(self) -> None:
        await self.db.add_currency(1, "gold", 30_000)
        with self.assertRaises(InsufficientFunds) as raised:
            await self.db.breakthrough(1)
        self.assertEqual(raised.exception.currency, "common_cert")

    async def test_aside_locked_below_five_star(self) -> None:
        await self.db.add_currency(1, "shukaron", 50)
        with self.assertRaises(AsideLocked):
            await self.db.level_up_aside(1)

    async def test_aside_levels_cost_shukaron_after_five_star(self) -> None:
        await self.db.add_currency(1, "gold", 10**6)
        await self.db.add_currency(1, "common_cert", 12)
        await self.db.add_currency(1, "apostle", 95)
        await self.db.add_currency(1, "shukaron", 50)
        for _ in range(economy.MAX_STAR - 1):
            await self.db.breakthrough(1)
        character, user = await self.db.level_up_aside(1)
        self.assertEqual(character["star"], economy.MAX_STAR)
        self.assertEqual(character["aside_level"], 2)
        self.assertEqual(user["shukaron"], 50 - economy.aside_cost(1))
        await self.db.revoke_currency(1, "shukaron", user["shukaron"], 99, "drain")
        with self.assertRaises(InsufficientFunds):
            await self.db.level_up_aside(1)

    async def test_transfer_moves_currency(self) -> None:
        sender, receiver = await self.db.transfer(1, 2, "gold", 300)
        self.assertEqual(sender["gold"], economy.STARTING_BALANCE["gold"] - 300)
        self.assertEqual(receiver["gold"], economy.STARTING_BALANCE["gold"] + 300)
        with self.assertRaises(InvalidTransfer):
            await self.db.transfer(1, 1, "gold", 1)
        with self.assertRaises(InsufficientFunds):
            await self.db.transfer(1, 2, "gold", 10**7)

    async def test_unlimited_transfer_does_not_charge_sender(self) -> None:
        sender, receiver = await self.db.transfer(3, 4, "macaron", 5000, unlimited=True)
        self.assertEqual(sender["macaron"], 0)
        self.assertEqual(receiver["macaron"], 5000)

    async def test_purchase_inventory_and_use(self) -> None:
        items = await self.db.list_items()
        potion = next(item for item in items if item["reward_kind"] == "xp")
        item, user, owned = await self.db.purchase(1, potion["id"])
        self.assertEqual(owned, 1)
        self.assertEqual(item["name"], potion["name"])
        self.assertEqual(user["gold"], economy.STARTING_BALANCE["gold"] - potion["price_amount"])
        inventory = await self.db.inventory(1)
        self.assertEqual(len(inventory), 1)
        self.assertEqual(inventory[0]["quantity"], 1)

        used, character, user_after, _rolled = await self.db.use_item(1, potion["id"])
        expected = economy.apply_xp(1, 0, 1, used["reward_amount"])
        self.assertEqual(character["level"], expected.level)
        self.assertEqual(character["xp"], expected.xp)
        self.assertEqual(await self.db.inventory(1), [])
        with self.assertRaises(UnknownItem):
            await self.db.use_item(1, potion["id"])

    async def test_level_up_reward_is_gold_not_pollen(self) -> None:
        await self.db.get_profile(1)
        character, levels, rewards = await self.db.add_xp(1, 100)
        self.assertEqual(character["level"], 2)
        self.assertEqual(levels, 1)
        self.assertEqual(rewards, {"gold": 70})
        user = await self.db.get_user(1)
        self.assertEqual(user["gold"], economy.STARTING_BALANCE["gold"] + 70)
        self.assertEqual(user["pollen"], 0)

    async def test_pollen_shop_is_separate(self) -> None:
        general = await self.db.list_items()
        pollen_items = await self.db.list_items(shop="pollen")
        self.assertTrue(pollen_items)
        self.assertTrue(all(item["shop"] == "pollen" for item in pollen_items))
        self.assertTrue(all(item["price_currency"] == "pollen" for item in pollen_items))
        self.assertNotIn(pollen_items[0]["id"], {item["id"] for item in general})

        chosen = pollen_items[0]
        await self.db.add_currency(1, "pollen", chosen["price_amount"])
        _item, user, owned = await self.db.purchase(
            1, chosen["id"], shop="pollen"
        )
        self.assertEqual(user["pollen"], 0)
        self.assertEqual(owned, 1)
        with self.assertRaises(UnknownItem):
            await self.db.purchase(1, chosen["id"], shop="general")

    async def test_purchase_respects_user_limit(self) -> None:
        items = await self.db.list_items()
        limited = next(item for item in items if item["per_user_limit"])
        await self.db.add_currency(1, "gold", 10**6)
        await self.db.add_currency(1, "crayon", 10**4)
        for _ in range(limited["per_user_limit"]):
            await self.db.purchase(1, limited["id"])
        with self.assertRaises(ShopLimitReached):
            await self.db.purchase(1, limited["id"])

    async def test_purchase_needs_funds(self) -> None:
        items = await self.db.list_items()
        affordable = next(item for item in items if item["price_currency"] == "gold")
        await self.db.revoke_currency(
            1, "gold", economy.STARTING_BALANCE["gold"], 99, "drain"
        )
        with self.assertRaises(InsufficientFunds):
            await self.db.purchase(1, affordable["id"])

    async def test_quest_progress_and_claim(self) -> None:
        quests = {quest["key"] for quest in await self.db.quests(1)}
        self.assertIn("chat", quests)
        with self.assertRaises(QuestNotCompleted):
            await self.db.claim_quest(1, "chat")

        chat = economy.QUEST_BY_KEY["chat"]
        for _ in range(chat.goal):
            await self.db.bump_quest(1, "chat")
        template, user = await self.db.claim_quest(1, "chat")
        self.assertEqual(template.key, "chat")
        self.assertEqual(user["gold"], economy.STARTING_BALANCE["gold"] + chat.rewards.get("gold", 0))
        with self.assertRaises(QuestAlreadyClaimed):
            await self.db.claim_quest(1, "chat")

    async def test_attendance_daily_claim(self) -> None:
        user, rewards, streak = await self.db.claim_attendance(1)
        self.assertEqual(streak, 1)
        self.assertEqual(rewards, economy.attendance_rewards(1))
        self.assertEqual(user["gold"], economy.STARTING_BALANCE["gold"] + rewards["gold"])
        with self.assertRaises(AttendanceAlreadyClaimed):
            await self.db.claim_attendance(1)

    async def test_apostle_setup_class_aside_and_personality(self) -> None:
        character, user = await self.db.update_apostle(
            1, name="루미", role_class="서포터", aside_name="새벽별", personality="순수"
        )
        self.assertEqual(character["name"], "루미")
        self.assertEqual(character["role_class"], "서포터")
        self.assertEqual(character["aside_name"], "새벽별")
        self.assertEqual(character["personality"], "순수")
        self.assertEqual(user["gold"], economy.STARTING_BALANCE["gold"])

        again, _ = await self.db.update_apostle(
            1, name="루미2", role_class="탱커", personality="냉정"
        )
        self.assertEqual(again["id"], character["id"])
        self.assertEqual(again["name"], "루미2")
        self.assertEqual(again["role_class"], "탱커")
        self.assertEqual(len((await self.db.get_profile(1))["characters"]), 1)

        # 넘기지 않은 값은 유지된다.
        kept, _ = await self.db.update_apostle(1, personality="활발")
        self.assertEqual(kept["name"], "루미2")
        self.assertEqual(kept["role_class"], "탱커")
        self.assertEqual(kept["personality"], "활발")

        with self.assertRaises(ValueError):
            await self.db.update_apostle(1, name="")
        with self.assertRaises(ValueError):
            await self.db.update_apostle(1, role_class="힐러")
        with self.assertRaises(ValueError):
            await self.db.update_apostle(1, personality="무뚝뚝")

    async def test_active_character_switch(self) -> None:
        await self.db.get_profile(1)
        cursor = self.db.conn.execute(
            "INSERT INTO characters (user_id, name) VALUES (1, '두번째')"
        )
        selected = await self.db.set_active_character(1, cursor.lastrowid)
        self.assertEqual(selected["name"], "두번째")
        profile = await self.db.get_profile(1)
        self.assertEqual(profile["character"]["id"], selected["id"])
        with self.assertRaises(UnknownItem):
            await self.db.set_active_character(1, 999_999)

    async def test_season_close_rewards_and_resets(self) -> None:
        await self.db.add_xp(1, 10**6)
        await self.db.add_xp(2, 400)
        result = await self.db.close_season(99)
        self.assertEqual(result["season"]["number"], 1)
        self.assertEqual(result["new_number"], 2)
        self.assertEqual(result["results"][0]["user_id"], 1)
        self.assertEqual(result["results"][0]["level"], economy.max_level_for_star(1))
        profile = await self.db.get_profile(1)
        self.assertEqual(profile["character"]["level"], 1)
        self.assertEqual(profile["character"]["xp"], 0)
        top_reward = economy.SEASON_REWARDS[1].get("gold", 0)
        level_gold = economy.level_up_rewards_between(
            1, economy.max_level_for_star(1)
        )["gold"]
        self.assertEqual(
            profile["user"]["gold"],
            economy.STARTING_BALANCE["gold"] + level_gold + top_reward,
        )
        self.assertEqual((await self.db.current_season())["number"], 2)
        self.assertEqual(len(await self.db.leaderboard(10)), 2)

    async def test_active_characters_reports_star(self) -> None:
        await self.db.add_currency(1, "gold", 10**6)
        await self.db.add_currency(1, "common_cert", 12)
        await self.db.add_xp(1, 10**6)
        await self.db.add_xp(2, 10)
        rows = {row["user_id"]: row for row in await self.db.active_characters()}
        self.assertEqual(rows[1]["star"], 1)
        self.assertEqual(rows[2]["star"], 1)
        await self.db.breakthrough(1)
        rows = {row["user_id"]: row for row in await self.db.active_characters()}
        self.assertEqual(rows[1]["star"], 2)

    async def test_dungeon_channel_config(self) -> None:
        await self.db.set_dungeon_channel(101, 201, "gta")
        await self.db.set_dungeon_channel(101, 202, "clone")
        rows = {
            row["channel_id"]: row["dungeon_key"]
            for row in await self.db.get_dungeon_channels(101)
        }
        self.assertEqual(rows, {201: "gta", 202: "clone"})

        await self.db.set_dungeon_channel(101, 201, "sugarfree")
        rows = {
            row["channel_id"]: row["dungeon_key"]
            for row in await self.db.get_dungeon_channels(101)
        }
        self.assertEqual(rows[201], "sugarfree")

        await self.db.remove_dungeon_channel(101, 201)
        self.assertEqual(
            [row["channel_id"] for row in await self.db.get_dungeon_channels(101)], [202]
        )
        with self.assertRaises(ValueError):
            await self.db.set_dungeon_channel(101, 203, "unknown")

    async def test_dungeon_entry_cooldown(self) -> None:
        self.assertTrue(await self.db.claim_dungeon_entry(1, 101))
        self.assertFalse(await self.db.claim_dungeon_entry(1, 101))
        self.assertTrue(await self.db.claim_dungeon_entry(2, 101))

    async def test_new_currencies(self) -> None:
        user = await self.db.get_user(1)
        self.assertEqual(user["apostle"], 0)
        self.assertEqual(user["marshmallow"], 0)
        self.assertEqual(user["common_cert"], 0)
        self.assertEqual(user["marshmallow_mid"], 0)
        self.assertEqual(user["marshmallow_high"], 0)
        user = await self.db.add_currency(1, "apostle", 3, detail="test")
        self.assertEqual(user["apostle"], 3)
        user = await self.db.add_currency(1, "common_cert", 12, detail="test")
        self.assertEqual(user["common_cert"], 12)
        user = await self.db.add_currency(1, "marshmallow_mid", 10, detail="test")
        self.assertEqual(user["marshmallow_mid"], 10)
        user = await self.db.add_currency(1, "marshmallow_high", 5, detail="test")
        self.assertEqual(user["marshmallow_high"], 5)

    async def test_cook_and_serve(self) -> None:
        await self.db.add_currency(1, "macaron", 20)
        stock, user = await self.db.cook(1, "cookie")
        self.assertEqual(stock["cookie"], 1)
        self.assertEqual(user["macaron"], 0)

        user, rewards, levels = await self.db.serve_dish(1, "cookie")
        self.assertEqual(user["affinity"], 25)
        self.assertEqual(levels, 0)
        self.assertEqual(rewards, {})
        self.assertEqual(await self.db.dish_stock(1), {})

    async def test_cook_insufficient_funds(self) -> None:
        with self.assertRaises(InsufficientFunds):
            await self.db.cook(1, "feast")

    async def test_serve_without_dish(self) -> None:
        with self.assertRaises(DishMissing):
            await self.db.serve_dish(1, "cookie")

    async def test_affinity_reward(self) -> None:
        await self.db.get_user(1)
        self.db.conn.execute("UPDATE users SET affinity = 240 WHERE user_id = 1")
        await self.db.add_currency(1, "macaron", 20)
        await self.db.cook(1, "cookie")
        user, rewards, levels = await self.db.serve_dish(1, "cookie")
        self.assertEqual(user["affinity"], 265)
        self.assertEqual(levels, 1)
        self.assertEqual(rewards, {"macaron": 200})
        self.assertEqual(user["macaron"], 200)

    async def test_affinity_caps_at_max(self) -> None:
        await self.db.get_user(1)
        self.db.conn.execute("UPDATE users SET affinity = 990 WHERE user_id = 1")
        await self.db.add_currency(1, "macaron", 20)
        await self.db.cook(1, "cookie")
        user, _rewards, _levels = await self.db.serve_dish(1, "cookie")
        self.assertEqual(user["affinity"], economy.AFFINITY_MAX)

    async def test_dish_random_box(self) -> None:
        self.db.conn.execute(
            "INSERT INTO shop_items (name, description, price_currency, price_amount, "
            "reward_kind, reward_currency, reward_amount) "
            "VALUES ('테스트 상자', '', 'gold', 1, 'dish', NULL, 1)"
        )
        item_id = self.db.conn.execute(
            "SELECT id FROM shop_items WHERE name = '테스트 상자'"
        ).fetchone()["id"]
        self.db.conn.execute(
            "INSERT INTO inventory (user_id, item_id, quantity) VALUES (1, ?, 1)", (item_id,)
        )
        _used, _character, _user, rolled = await self.db.use_item(1, item_id)
        self.assertIn(rolled, economy.DISH_BY_KEY)
        self.assertEqual(await self.db.dish_stock(1), {rolled: 1})

    async def test_skill_level_up(self) -> None:
        await self.db.add_currency(1, "marshmallow", 20)
        await self.db.add_currency(1, "gold", 20_000)
        character, user = await self.db.level_up_skill(1)
        self.assertEqual(character["skill_level"], 2)
        self.assertEqual(user["marshmallow"], 5)
        self.assertEqual(user["gold"], economy.STARTING_BALANCE["gold"])

        with self.assertRaises(InsufficientFunds):
            await self.db.level_up_skill(2)

    async def test_skill_max_level(self) -> None:
        await self.db.get_profile(1)
        self.db.conn.execute(
            "UPDATE characters SET skill_level = ? WHERE user_id = 1",
            (economy.MAX_SKILL_LEVEL,),
        )
        self.db.conn.commit()
        with self.assertRaises(MaxSkillLevelReached):
            await self.db.level_up_skill(1)

    async def test_skill_capped_by_aside_level(self) -> None:
        await self.db.get_profile(1)
        self.db.conn.execute(
            "UPDATE characters SET skill_level = 10 WHERE user_id = 1"
        )
        self.db.conn.commit()
        await self.db.add_currency(1, "marshmallow", 200)
        await self.db.add_currency(1, "marshmallow_mid", 50)
        await self.db.add_currency(1, "marshmallow_high", 40)
        await self.db.add_currency(1, "gold", 200_000)
        with self.assertRaises(SkillLevelCapped) as caught:
            await self.db.level_up_skill(1)
        self.assertEqual(caught.exception.cap, 10)
        self.assertEqual(caught.exception.required_aside, 2)

        self.db.conn.execute("UPDATE characters SET aside_level = 4 WHERE user_id = 1")
        self.db.conn.commit()
        character, _user = await self.db.level_up_skill(1)
        self.assertEqual(character["skill_level"], 11)

    async def test_skill_bonus_applies_to_xp(self) -> None:
        await self.db.get_profile(1)
        self.db.conn.execute(
            "UPDATE characters SET skill_level = ? WHERE user_id = 1",
            (economy.MAX_SKILL_LEVEL,),
        )
        self.db.conn.commit()
        await self.db.add_xp(1, 10)
        self.assertEqual((await self.db.get_profile(1))["character"]["xp"], 13)

    async def test_garden_plant_and_harvest(self) -> None:
        await self.db.get_user(1)
        plot = await self.db.plant_crop(1, "moka")
        self.assertEqual(plot["slot"], 1)
        moka = economy.GARDEN_BY_KEY["moka"]
        self.assertEqual(
            (await self.db.get_user(1))["gold"], economy.STARTING_BALANCE["gold"] - moka.seed_cost
        )

        self.assertEqual(await self.db.harvest_garden(1), [])

        self.db.conn.execute(
            "UPDATE garden_plots SET planted_at = planted_at - 3600 WHERE user_id = 1"
        )
        harvested = await self.db.harvest_garden(1, rng=lambda: 0.99)
        self.assertEqual(len(harvested), 1)
        self.assertEqual(harvested[0]["currency"], "pollen")
        self.assertEqual(harvested[0]["amount"], moka.yield_amount)
        self.assertFalse(harvested[0]["lucky"])
        self.assertEqual((await self.db.get_user(1))["pollen"], moka.yield_amount)
        self.assertEqual(await self.db.garden_plots(1), [])

    async def test_garden_lucky_harvest(self) -> None:
        await self.db.add_currency(1, "gold", 1000)
        await self.db.plant_crop(1, "crayon")
        self.db.conn.execute(
            "UPDATE garden_plots SET planted_at = planted_at - 9999 WHERE user_id = 1"
        )
        harvested = await self.db.harvest_garden(1, rng=lambda: 0.0)
        self.assertTrue(harvested[0]["lucky"])
        self.assertEqual(
            harvested[0]["amount"],
            economy.GARDEN_BY_KEY["crayon"].yield_amount * economy.GARDEN_LUCKY_MULTIPLIER,
        )

    async def test_garden_slots_and_funds(self) -> None:
        await self.db.add_currency(1, "gold", 5000)
        for _ in range(economy.GARDEN_SLOTS):
            await self.db.plant_crop(1, "moka")
        with self.assertRaises(GardenFull):
            await self.db.plant_crop(1, "moka")
        with self.assertRaises(ValueError):
            await self.db.plant_crop(1, "unknown")
        await self.db.plant_crop(2, "gold")
        with self.assertRaises(InsufficientFunds):
            await self.db.plant_crop(2, "gold")

    async def test_guild_settings_round_trip(self) -> None:
        empty = await self.db.get_guild_settings(777)
        self.assertIsNone(empty["xp_cooldown"])
        updated = await self.db.update_guild_settings(
            777, xp_cooldown=30, levelup_announce=0, announce_channel_id=1234
        )
        self.assertEqual(updated["xp_cooldown"], 30)
        self.assertEqual(updated["levelup_announce"], 0)
        self.assertEqual(updated["announce_channel_id"], 1234)
        ignored = await self.db.update_guild_settings(777, hacker="nope")
        self.assertEqual(ignored["xp_cooldown"], 30)

    async def test_admin_item_grant_and_audit(self) -> None:
        item = (await self.db.list_items())[0]
        granted, _ = await self.db.grant_item(1, item["id"], 2, 999)
        self.assertEqual(granted["name"], item["name"])
        inventory = await self.db.inventory(1)
        self.assertEqual(inventory[0]["quantity"], 2)
        log = await self.db.audit_log(5)
        self.assertEqual(log[0]["action"], "item_grant")
        self.assertEqual(log[0]["actor_id"], 999)
        await self.db.record_admin(999, "custom", 1, "detail")
        self.assertEqual((await self.db.audit_log(1))[0]["action"], "custom")

    async def test_add_and_disable_item(self) -> None:
        item = await self.db.add_item(
            999,
            name="테스트 아이템",
            description="테스트",
            price_currency="gold",
            price_amount=10,
            reward_kind="currency",
            reward_currency="macaron",
            reward_amount=3,
        )
        self.assertTrue(item["enabled"])
        disabled = await self.db.disable_item(item["id"], 999)
        self.assertEqual(disabled["enabled"], 0)
        active = await self.db.list_items()
        self.assertNotIn(item["id"], [row["id"] for row in active])
        with self.assertRaises(ValueError):
            await self.db.add_item(
                999,
                name="테스트 아이템",
                description="",
                price_currency="gold",
                price_amount=0,
                reward_kind="currency",
                reward_currency="macaron",
                reward_amount=1,
            )

    async def test_backup_creates_file_and_prunes(self) -> None:
        directory = self.directory / "backups"
        first = await self.db.backup(str(directory), 2)
        self.assertTrue(pathlib.Path(first).exists())
        second = await self.db.backup(str(directory), 2)
        self.assertTrue(pathlib.Path(second).exists())

    async def test_legacy_database_migration(self) -> None:
        legacy_path = self.directory / "legacy.db"
        connection = sqlite3.connect(legacy_path)
        connection.executescript(
            "CREATE TABLE users ("
            " user_id INTEGER PRIMARY KEY, gold INTEGER NOT NULL DEFAULT 0,"
            " crayon INTEGER NOT NULL DEFAULT 0, eleif INTEGER NOT NULL DEFAULT 0,"
            " macaron INTEGER NOT NULL DEFAULT 0, shukaron INTEGER NOT NULL DEFAULT 0,"
            " level INTEGER NOT NULL DEFAULT 1, xp INTEGER NOT NULL DEFAULT 0,"
            " star INTEGER NOT NULL DEFAULT 1, aside_level INTEGER NOT NULL DEFAULT 1);"
        )
        connection.execute(
            "INSERT INTO users VALUES (55, 100, 10, 0, 0, 0, 12, 34, 3, 4)"
        )
        connection.commit()
        connection.close()

        legacy_db = Database(legacy_path)
        await legacy_db.connect()
        try:
            profile = await legacy_db.get_profile(55)
            self.assertEqual(profile["user"]["gold"], 100)
            self.assertEqual(profile["user"]["apostle"], 0)
            self.assertEqual(profile["user"]["marshmallow"], 0)
            self.assertEqual(profile["user"]["pollen"], 0)
            self.assertEqual(profile["user"]["common_cert"], 0)
            self.assertEqual(profile["user"]["marshmallow_mid"], 0)
            self.assertEqual(profile["user"]["marshmallow_high"], 0)
            self.assertEqual(profile["user"]["refine_stone"], 0)
            self.assertEqual(profile["user"]["refine_stone_mid"], 0)
            self.assertEqual(profile["user"]["refine_stone_high"], 0)
            self.assertEqual(
                legacy_db.conn.execute("PRAGMA user_version").fetchone()[0],
                19,
            )
            self.assertTrue(await legacy_db.list_items(shop="pollen"))
            self.assertEqual(profile["character"]["level"], 12)
            self.assertEqual(profile["character"]["xp"], 34)
            self.assertEqual(profile["character"]["star"], 3)
            self.assertEqual(profile["character"]["aside_level"], 4)
        finally:
            await legacy_db.close()

    async def test_v15_database_migration_adds_new_currencies(self) -> None:
        legacy_path = self.directory / "v15.db"
        connection = sqlite3.connect(legacy_path)
        connection.executescript(
            "CREATE TABLE users ("
            " user_id INTEGER PRIMARY KEY, gold INTEGER NOT NULL DEFAULT 0,"
            " pollen INTEGER NOT NULL DEFAULT 0, crayon INTEGER NOT NULL DEFAULT 0,"
            " eleif INTEGER NOT NULL DEFAULT 0, macaron INTEGER NOT NULL DEFAULT 0,"
            " shukaron INTEGER NOT NULL DEFAULT 0, apostle INTEGER NOT NULL DEFAULT 0,"
            " marshmallow INTEGER NOT NULL DEFAULT 0,"
            " affinity INTEGER NOT NULL DEFAULT 0, active_character_id INTEGER,"
            " created_at INTEGER NOT NULL DEFAULT 0);"
            "CREATE TABLE shop_items ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " name TEXT NOT NULL UNIQUE, description TEXT NOT NULL DEFAULT '',"
            " price_currency TEXT NOT NULL, price_amount INTEGER NOT NULL,"
            " reward_kind TEXT NOT NULL, reward_currency TEXT,"
            " reward_amount INTEGER NOT NULL, stock INTEGER,"
            " per_user_limit INTEGER, available_until INTEGER,"
            " enabled INTEGER NOT NULL DEFAULT 1,"
            " shop TEXT NOT NULL DEFAULT 'general');"
            "INSERT INTO shop_items "
            "(name, description, price_currency, price_amount, reward_kind, "
            " reward_currency, reward_amount) "
            "VALUES ('크레용 세트', '사용하면 크레용 40개', 'gold', 400, 'currency', "
            " 'crayon', 40);"
            "PRAGMA user_version = 15;"
        )
        connection.execute(
            "INSERT INTO users (user_id, gold, apostle) VALUES (77, 500, 7)"
        )
        connection.commit()
        connection.close()

        upgraded = Database(legacy_path)
        await upgraded.connect()
        try:
            profile = await upgraded.get_profile(77)
            self.assertEqual(profile["user"]["gold"], 500)
            self.assertEqual(profile["user"]["apostle"], 7)
            self.assertEqual(profile["user"]["common_cert"], 0)
            self.assertEqual(profile["user"]["marshmallow_mid"], 0)
            self.assertEqual(profile["user"]["marshmallow_high"], 0)
            self.assertEqual(profile["user"]["refine_stone"], 0)
            self.assertEqual(profile["user"]["refine_stone_mid"], 0)
            self.assertEqual(profile["user"]["refine_stone_high"], 0)
            self.assertEqual(
                upgraded.conn.execute("PRAGMA user_version").fetchone()[0], 19
            )
            names = {item["name"] for item in await upgraded.list_items()}
            self.assertIn("1성 공동 교단 증명서", names)
            self.assertIn("크레파스 세트", names)
            self.assertNotIn("크레용 세트", names)
        finally:
            await upgraded.close()

    async def test_v17_database_migration_splits_refine_stones(self) -> None:
        legacy_path = self.directory / "v17.db"
        connection = sqlite3.connect(legacy_path)
        connection.executescript(
            "CREATE TABLE users ("
            " user_id INTEGER PRIMARY KEY, gold INTEGER NOT NULL DEFAULT 0,"
            " pollen INTEGER NOT NULL DEFAULT 0, crayon INTEGER NOT NULL DEFAULT 0,"
            " eleif INTEGER NOT NULL DEFAULT 0, macaron INTEGER NOT NULL DEFAULT 0,"
            " shukaron INTEGER NOT NULL DEFAULT 0, apostle INTEGER NOT NULL DEFAULT 0,"
            " refine_stone INTEGER NOT NULL DEFAULT 0,"
            " common_cert INTEGER NOT NULL DEFAULT 0,"
            " marshmallow INTEGER NOT NULL DEFAULT 0,"
            " marshmallow_mid INTEGER NOT NULL DEFAULT 0,"
            " marshmallow_high INTEGER NOT NULL DEFAULT 0,"
            " affinity INTEGER NOT NULL DEFAULT 0, active_character_id INTEGER,"
            " created_at INTEGER NOT NULL DEFAULT 0);"
            "CREATE TABLE characters ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,"
            " name TEXT NOT NULL, level INTEGER NOT NULL DEFAULT 1,"
            " xp INTEGER NOT NULL DEFAULT 0, star INTEGER NOT NULL DEFAULT 1,"
            " aside_level INTEGER NOT NULL DEFAULT 1,"
            " skill_level INTEGER NOT NULL DEFAULT 1,"
            " gear_rank INTEGER NOT NULL DEFAULT 1);"
            "CREATE TABLE character_gear ("
            " character_id INTEGER NOT NULL, slot INTEGER NOT NULL,"
            " enhance INTEGER NOT NULL DEFAULT 0,"
            " PRIMARY KEY (character_id, slot));"
            "INSERT INTO users (user_id, gold, refine_stone, active_character_id) "
            "VALUES (99, 500, 12, 1);"
            "INSERT INTO characters (id, user_id, name, gear_rank) "
            "VALUES (1, 99, '시온', 5);"
            "INSERT INTO character_gear (character_id, slot, enhance) VALUES (1, 1, 3);"
            "CREATE TABLE shop_items ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " name TEXT NOT NULL UNIQUE, description TEXT NOT NULL DEFAULT '',"
            " price_currency TEXT NOT NULL, price_amount INTEGER NOT NULL,"
            " reward_kind TEXT NOT NULL, reward_currency TEXT,"
            " reward_amount INTEGER NOT NULL, stock INTEGER,"
            " per_user_limit INTEGER, available_until INTEGER,"
            " enabled INTEGER NOT NULL DEFAULT 1,"
            " shop TEXT NOT NULL DEFAULT 'general');"
            "INSERT INTO shop_items "
            "(name, description, price_currency, price_amount, reward_kind, "
            " reward_currency, reward_amount) "
            "VALUES ('제련석 꾸러미', '사용하면 제련석 5개', 'gold', 600, "
            " 'currency', 'refine_stone', 5);"
            "INSERT INTO shop_items "
            "(name, description, price_currency, price_amount, reward_kind, "
            " reward_currency, reward_amount) "
            "VALUES ('고급 마시멜로 꾸러미', '사용하면 고급 마시멜로 5개', "
            " 'gold', 6000, 'currency', 'marshmallow_high', 5);"
            "PRAGMA user_version = 17;"
        )
        connection.commit()
        connection.close()

        upgraded = Database(legacy_path)
        await upgraded.connect()
        try:
            profile = await upgraded.get_profile(99)
            self.assertEqual(profile["user"]["refine_stone"], 12)
            self.assertEqual(profile["user"]["refine_stone_mid"], 0)
            self.assertEqual(profile["user"]["refine_stone_high"], 0)
            self.assertEqual(profile["character"]["gear_enhance"][1], 3)
            names = {item["name"] for item in await upgraded.list_items()}
            self.assertIn("하급 제련석 꾸러미", names)
            self.assertIn("중급 제련석 꾸러미", names)
            self.assertIn("상급 제련석 꾸러미", names)
            self.assertNotIn("제련석 꾸러미", names)
            self.assertIn("상급 마시멜로 꾸러미", names)
            self.assertNotIn("고급 마시멜로 꾸러미", names)
            self.assertEqual(
                upgraded.conn.execute("PRAGMA user_version").fetchone()[0], 19
            )
        finally:
            await upgraded.close()

    async def test_v16_database_migration_adds_gear_slots(self) -> None:
        legacy_path = self.directory / "v16.db"
        connection = sqlite3.connect(legacy_path)
        connection.executescript(
            "CREATE TABLE users ("
            " user_id INTEGER PRIMARY KEY, gold INTEGER NOT NULL DEFAULT 0,"
            " pollen INTEGER NOT NULL DEFAULT 0, crayon INTEGER NOT NULL DEFAULT 0,"
            " eleif INTEGER NOT NULL DEFAULT 0, macaron INTEGER NOT NULL DEFAULT 0,"
            " shukaron INTEGER NOT NULL DEFAULT 0, apostle INTEGER NOT NULL DEFAULT 0,"
            " common_cert INTEGER NOT NULL DEFAULT 0,"
            " marshmallow INTEGER NOT NULL DEFAULT 0,"
            " marshmallow_mid INTEGER NOT NULL DEFAULT 0,"
            " marshmallow_high INTEGER NOT NULL DEFAULT 0,"
            " affinity INTEGER NOT NULL DEFAULT 0, active_character_id INTEGER,"
            " created_at INTEGER NOT NULL DEFAULT 0);"
            "CREATE TABLE characters ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,"
            " name TEXT NOT NULL, level INTEGER NOT NULL DEFAULT 1,"
            " xp INTEGER NOT NULL DEFAULT 0, star INTEGER NOT NULL DEFAULT 1,"
            " aside_level INTEGER NOT NULL DEFAULT 1,"
            " skill_level INTEGER NOT NULL DEFAULT 1,"
            " gear_rank INTEGER NOT NULL DEFAULT 1);"
            "INSERT INTO users (user_id, gold, active_character_id) "
            "VALUES (88, 500, 1);"
            "INSERT INTO characters (id, user_id, name, gear_rank) "
            "VALUES (1, 88, '시온', 4);"
            "PRAGMA user_version = 16;"
        )
        connection.commit()
        connection.close()

        upgraded = Database(legacy_path)
        await upgraded.connect()
        try:
            profile = await upgraded.get_profile(88)
            self.assertEqual(profile["user"]["refine_stone"], 0)
            self.assertEqual(profile["user"]["refine_stone_mid"], 0)
            self.assertEqual(profile["user"]["refine_stone_high"], 0)
            self.assertEqual(profile["character"]["gear_rank"], 4)
            self.assertEqual(profile["gear_power"], gear.gear_power_for_rank(4))
            rows = upgraded.conn.execute(
                "SELECT slot, enhance FROM character_gear "
                "WHERE character_id = 1 ORDER BY slot"
            ).fetchall()
            self.assertEqual([row["slot"] for row in rows], [1, 2, 3, 4, 5, 6])
            self.assertEqual([row["enhance"] for row in rows], [0] * 6)
            self.assertEqual(
                upgraded.conn.execute("PRAGMA user_version").fetchone()[0], 19
            )
        finally:
            await upgraded.close()


if __name__ == "__main__":
    unittest.main()
