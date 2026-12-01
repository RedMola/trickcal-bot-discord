"""랭킹·프로필·시즌 명령."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

import access
import i18n
import ui

if TYPE_CHECKING:
    from main import TrickcalBot


class SocialCog(commands.Cog, name="소셜"):
    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot

    @app_commands.command(
        name=i18n.command_name("ranking", "랭킹"),
        description=i18n.description("Show the character leaderboard.", "캐릭터 랭킹을 봅니다."),
    )
    @app_commands.describe(limit="표시할 인원 (1~25)")
    async def ranking(
        self, interaction: discord.Interaction, limit: app_commands.Range[int, 1, 25] = 10
    ) -> None:
        rows = await self.bot.db.leaderboard(limit)
        season = await self.bot.db.current_season()
        await interaction.response.send_message(
            embed=ui.ranking_embed(rows, title=f"랭킹 · 시즌 {season['number']}")
        )

    @app_commands.command(
        name=i18n.command_name("profile", "프로필"),
        description=i18n.description("Show a member profile.", "유저 프로필을 봅니다."),
    )
    @app_commands.describe(user="조회할 유저 (비우면 나)")
    async def profile(
        self, interaction: discord.Interaction, user: discord.Member | None = None
    ) -> None:
        target = user or interaction.user
        profile = await self.bot.db.get_profile(target.id)
        unlimited = access.has_unlimited_currency(target)
        await interaction.response.send_message(
            embed=ui.profile_embed(
                profile, title=f"{target.display_name} 님의 프로필", unlimited=unlimited
            )
        )

    @app_commands.command(
        name=i18n.command_name("season", "시즌"),
        description=i18n.description("Show the current season.", "현재 시즌 정보와 순위를 봅니다."),
    )
    async def season(self, interaction: discord.Interaction) -> None:
        season = await self.bot.db.current_season()
        top = await self.bot.db.leaderboard(5)
        await interaction.response.send_message(embed=ui.season_embed(season, top))


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(SocialCog(bot))
