"""채팅 경험치 자동 적립과 레벨업 알림."""

from __future__ import annotations

import random
import time
from typing import TYPE_CHECKING

import discord
from discord.ext import commands

import economy
from config import settings

if TYPE_CHECKING:
    from main import TrickcalBot


class LevelingCog(commands.Cog, name="성장"):
    """메시지를 보내면 경험치가 쌓이고, 상한까지 자동으로 레벨업한다."""

    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot
        # (길드, 유저) -> 마지막 경험치 지급 시각 (monotonic)
        self._last_xp: dict[tuple[int, int], float] = {}

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None:
            return
        if message.type not in (discord.MessageType.default, discord.MessageType.reply):
            return

        key = (message.guild.id, message.author.id)
        now = time.monotonic()
        if now - self._last_xp.get(key, 0.0) < settings.xp_cooldown:
            return
        self._last_xp[key] = now
        self._prune_cooldowns(now)

        low, high = sorted((settings.xp_min, settings.xp_max))
        gained = random.randint(low, high)
        user, levels_gained = await self.bot.db.add_xp(message.author.id, gained)
        if levels_gained > 0 and settings.levelup_announce:
            await self._announce(message, user, levels_gained)

    async def _announce(
        self, message: discord.Message, user: dict[str, object], levels_gained: int
    ) -> None:
        lines = [
            f"🎉 {message.author.mention} 님이 **Lv.{user['level']}** 이 되었습니다! "
            f"(+{levels_gained}레벨)"
        ]
        if economy.is_level_capped(int(user["level"]), int(user["star"])):
            lines.append("레벨 상한에 도달했어요. `/돌파`로 성급을 올리면 더 성장할 수 있어요.")
        try:
            await message.channel.send("\n".join(lines))
        except discord.HTTPException:
            pass  # 알림 실패가 경험치 적립을 막지는 않는다

    def _prune_cooldowns(self, now: float) -> None:
        if len(self._last_xp) < 5_000:
            return
        limit = now - settings.xp_cooldown
        for key, seen in list(self._last_xp.items()):
            if seen < limit:
                del self._last_xp[key]


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(LevelingCog(bot))
