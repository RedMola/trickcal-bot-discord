"""임베드 렌더링 스모크 테스트.

실제 디스코드 서버 없이도 임베드가 디스코드 제한(필드 25개·6000자)을
넘지 않는지 확인한다.
"""

import pathlib
import tempfile
import unittest

import ui
from db import Database


class EmbedRenderTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.directory = pathlib.Path(tempfile.mkdtemp(prefix="trickcal-ui-"))
        self.db = Database(self.directory / "bot.db")
        await self.db.connect()

    async def asyncTearDown(self) -> None:
        await self.db.close()

    async def test_core_embeds_fit_discord_limits(self) -> None:
        profile = await self.db.get_profile(1)
        embeds = [
            ui.profile_embed(profile),
            ui.wallet_embed(profile["user"], profile["character"]),
            ui.gear_embed(await self.db.gear_state(1)),
            ui.board_embed(await self.db.board_state(1)),
            ui.quests_embed(await self.db.quests(1)),
        ]
        for embed in embeds:
            self.assertTrue(embed.title)
            self.assertLessEqual(len(embed.fields), 25)
            self.assertLessEqual(len(embed), 6000)


if __name__ == "__main__":
    unittest.main()
