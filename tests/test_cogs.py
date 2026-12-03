import pathlib
import tempfile
import unittest

import discord
from discord.ext import commands

import i18n
from db import Database

EXTENSIONS = (
    "cogs.economy",
    "cogs.shop",
    "cogs.character",
    "cogs.social",
    "cogs.admin",
    "cogs.leveling",
    "cogs.dungeon",
    "cogs.garden",
    "cogs.banquet",
    "cogs.board",
    "cogs.codex",
)


class CogLoadTest(unittest.IsolatedAsyncioTestCase):
    async def test_every_cog_loads_and_registers_commands(self) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)
        bot.db = Database(pathlib.Path(tempfile.mkdtemp(prefix="trickcal-cogs-")) / "bot.db")
        await bot.db.connect()
        try:
            for extension in EXTENSIONS:
                await bot.load_extension(extension)
            await bot.tree.set_translator(i18n.KoreanTranslator())
            self.assertEqual(len(bot.cogs), len(EXTENSIONS))
            self.assertGreaterEqual(len(bot.tree.get_commands()), 20)
            names = {command.name for command in bot.tree.get_commands()}
            for name in (
                "skill",
                "gear",
                "my-gear",
                "gear-upgrade",
                "gear-rankup",
            ):
                self.assertIn(name, names)
        finally:
            await bot.db.close()
            await bot.close()


if __name__ == "__main__":
    unittest.main()
