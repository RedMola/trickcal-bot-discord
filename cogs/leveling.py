"""채팅 경험치 자동 적립, 대화 퀘스트 진행, 레벨업 알림."""

from __future__ import annotations

import random
import time
from typing import TYPE_CHECKING, Any

import discord
from discord.ext import commands

import economy
import ui
from config import settings

if TYPE_CHECKING:
    from main import TrickcalBot


class LevelingCog(commands.Cog, name="성장"):
    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot
        # (길드, 유저) -> 마지막 경험치 지급 시각 (monotonic)
        self._last_xp: dict[tuple[int, int], float] = {}
        # 길드 설정 캐시 (초 단위 TTL)
        self._guild_cache: dict[int, tuple[float, dict[str, Any]]] = {}

    async def _guild_settings(self, guild_id: int) -> dict[str, Any]:
        cached = self._guild_cache.get(guild_id)
        now = time.monotonic()
        if cached is not None and now - cached[0] < 60:
            return cached[1]
        data = await self.bot.db.get_guild_settings(guild_id)
        if len(self._guild_cache) > 1000:
            self._guild_cache.clear()
        self._guild_cache[guild_id] = (now, data)
        return data

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None:
            return
        if message.type not in (discord.MessageType.default, discord.MessageType.reply):
            return

        guild_settings = await self._guild_settings(message.guild.id)
        cooldown = guild_settings["xp_cooldown"] or settings.xp_cooldown
        key = (message.guild.id, message.author.id)
        now = time.monotonic()
        if now - self._last_xp.get(key, 0.0) < cooldown:
            return
        self._last_xp[key] = now
        self._prune(now, cooldown)

        low, high = sorted((settings.xp_min, settings.xp_max))
        gained = random.randint(low, high)
        character, levels, rewards = await self.bot.db.add_xp(message.author.id, gained)
        await self.bot.db.bump_quest(message.author.id, "chat")

        announce = guild_settings["levelup_announce"]
        announce_enabled = settings.levelup_announce if announce is None else bool(announce)
        if levels > 0 and announce_enabled:
            await self._announce(
                message,
                character,
                levels,
                rewards,
                guild_settings["announce_channel_id"],
            )

    async def _announce(
        self,
        message: discord.Message,
        character: dict[str, Any],
        levels: int,
        rewards: dict[str, int],
        channel_id: int | None,
    ) -> None:
        lines = [
            f"🎉 {message.author.mention} 님이 **Lv.{character['level']}** 이 되었습니다! (+{levels}레벨)"
        ]
        if rewards:
            lines.append(f"레벨업 보상: {ui.reward_text(rewards)}")
        if economy.is_level_capped(character["level"], character["star"]):
            lines.append("레벨 상한에 도달했어요. `/돌파`로 성급을 올리면 더 성장할 수 있어요.")

        channel = message.channel
        if channel_id and message.guild is not None:
            found = message.guild.get_channel(channel_id)
            if found is not None:
                channel = found
        try:
            await channel.send("\n".join(lines))
        except discord.HTTPException:
            pass

    def _prune(self, now: float, cooldown: int) -> None:
        if len(self._last_xp) < 5000:
            return
        limit = now - cooldown
        for key, seen in list(self._last_xp.items()):
            if seen < limit:
                del self._last_xp[key]


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(LevelingCog(bot))
