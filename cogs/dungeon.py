"""던전 음성 채널 체류 보상."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Any

import discord
from discord import app_commands
from discord.ext import commands

import economy
import i18n
import ui

if TYPE_CHECKING:
    from main import TrickcalBot

log = logging.getLogger("trickcal.dungeon")

SETTLE_INTERVAL_SECONDS = 60
MAPPING_TTL_SECONDS = 60

DUNGEON_CHOICES = [
    app_commands.Choice(name=f"{dungeon.name} · {economy.CURRENCY_NAMES[dungeon.currency]}", value=dungeon.key)
    for dungeon in economy.DUNGEONS
]
DUNGEON_CHOICES.append(app_commands.Choice(name="없음 (설정 해제)", value="none"))


class DungeonCog(commands.Cog, name="던전"):
    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot
        # (길드, 유저) -> {"dungeon_key", "channel_id", "last", "accrued"}
        self._sessions: dict[tuple[int, int], dict[str, Any]] = {}
        self._mapping_cache: dict[int, tuple[float, dict[int, str]]] = {}
        self._task: asyncio.Task[None] | None = None

    async def cog_load(self) -> None:
        self._task = asyncio.create_task(self._settle_loop())

    async def cog_unload(self) -> None:
        if self._task is not None:
            self._task.cancel()

    # ------------------------------------------------------------ 정산
    async def _settle_loop(self) -> None:
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            await asyncio.sleep(SETTLE_INTERVAL_SECONDS)
            for key in list(self._sessions):
                try:
                    await self._settle(key, final=False)
                except Exception:  # noqa: BLE001 - 한 세션 실패가 루프를 멈추지 않게
                    log.exception("던전 정산 실패: %s", key)

    async def _settle(self, key: tuple[int, int], *, final: bool) -> None:
        session = self._sessions.get(key)
        if session is None:
            return

        now = time.monotonic()
        session["accrued"] += now - session["last"]
        session["last"] = now

        dungeon = economy.DUNGEON_BY_KEY[session["dungeon_key"]]
        amount, remainder = economy.dungeon_reward(session["accrued"], dungeon.per_tick)
        if final:
            self._sessions.pop(key, None)
        else:
            session["accrued"] = remainder
        if amount <= 0:
            return

        guild_id, user_id = key
        power = await self.bot.db.board_power(user_id)
        amount = economy.apply_board_bonus(amount, power)
        await self.bot.db.add_currency(
            user_id, dungeon.currency, amount, kind="dungeon", detail=dungeon.name
        )

    # ------------------------------------------------------------ 이벤트
    async def _mapping(self, guild_id: int) -> dict[int, str]:
        cached = self._mapping_cache.get(guild_id)
        now = time.monotonic()
        if cached is not None and now - cached[0] < MAPPING_TTL_SECONDS:
            return cached[1]
        rows = await self.bot.db.get_dungeon_channels(guild_id)
        mapping = {row["channel_id"]: row["dungeon_key"] for row in rows}
        self._mapping_cache[guild_id] = (now, mapping)
        return mapping

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if member.bot or member.guild is None or before.channel == after.channel:
            return

        mapping = await self._mapping(member.guild.id)
        key = (member.guild.id, member.id)

        if before.channel is not None and before.channel.id in mapping:
            await self._settle(key, final=True)

        if after.channel is not None and after.channel.id in mapping:
            self._sessions[key] = {
                "channel_id": after.channel.id,
                "dungeon_key": mapping[after.channel.id],
                "last": time.monotonic(),
                "accrued": 0.0,
            }
            if await self.bot.db.claim_dungeon_entry(member.id, member.guild.id):
                await self.bot.db.add_currency(
                    member.id,
                    economy.DUNGEON_ENTRY_CURRENCY,
                    economy.DUNGEON_ENTRY_AMOUNT,
                    kind="dungeon",
                    detail="던전 입장",
                )
        else:
            self._sessions.pop(key, None)

    # ------------------------------------------------------------ 명령
    @app_commands.command(
        name=i18n.command_name("dungeons", "던전"),
        description=i18n.description(
            "Show dungeon voice channel rewards.", "던전 음성 채널 보상을 확인합니다."
        ),
    )
    @app_commands.guild_only()
    async def dungeons(self, interaction: discord.Interaction) -> None:
        rows = await self.bot.db.get_dungeon_channels(interaction.guild_id)
        await interaction.response.send_message(embed=ui.dungeon_embed(rows))

    @app_commands.command(
        name=i18n.command_name("dungeon-config", "던전설정"),
        description=i18n.description(
            "[Admin] Map a voice channel to a dungeon.", "[관리자] 음성 채널을 던전으로 지정합니다."
        ),
    )
    @app_commands.describe(channel="던전 음성 채널", dungeon="보상 종류")
    @app_commands.choices(dungeon=DUNGEON_CHOICES)
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def dungeon_config(
        self, interaction: discord.Interaction, channel: discord.VoiceChannel, dungeon: str
    ) -> None:
        if dungeon == "none":
            await self.bot.db.remove_dungeon_channel(interaction.guild_id, channel.id)
        else:
            await self.bot.db.set_dungeon_channel(interaction.guild_id, channel.id, dungeon)
        self._mapping_cache.pop(interaction.guild_id, None)

        rows = await self.bot.db.get_dungeon_channels(interaction.guild_id)
        await interaction.response.send_message(embed=ui.dungeon_embed(rows), ephemeral=True)


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(DungeonCog(bot))
