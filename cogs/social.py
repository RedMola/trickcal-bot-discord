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
        description=i18n.description("Show the apostle leaderboard.", "사도 랭킹을 봅니다."),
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

    @app_commands.command(
        name=i18n.command_name("start", "시작"),
        description=i18n.description(
            "Show a quick guide for new users.", "봇 사용 가이드와 주요 명령어를 안내합니다."
        ),
    )
    async def start(self, interaction: discord.Interaction) -> None:
        embed = discord.Embed(
            title="트릭컬 봇 시작 가이드",
            description="처음이라면 아래 순서대로 따라와 주세요. 🎀",
            colour=0xF7A8B8,
        )
        embed.add_field(
            name="1. 첫 설정",
            value=(
                "서버에 가입하면 역할군·성격을 고르는 안내가 와요. "
                "`/사도설정`으로 언제든 바꿀 수 있어요."
            ),
            inline=False,
        )
        embed.add_field(
            name="2. 매일 하기",
            value="`/출석` · `/퀘스트` · `/퀘스트받기`",
            inline=False,
        )
        embed.add_field(
            name="3. 재화 벌기",
            value="`/던전` · `/정원심기` · `/정원수확`",
            inline=False,
        )
        embed.add_field(
            name="4. 성장",
            value="`/돌파` · `/어사이드` · `/스킬` · `/보드칠하기`",
            inline=False,
        )
        embed.add_field(
            name="5. 소셜",
            value="`/프로필` · `/랭킹` · `/시즌` · `/장비` · `/템검색`",
            inline=False,
        )
        embed.add_field(
            name="운영 (관리자)",
            value="`/서버설정` · `/던전설정` · `/환영설정` · `/역할매핑`",
            inline=False,
        )
        embed.set_footer(text="자세한 내용은 README 또는 /시작 을 다시 불러 보세요")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("ping", "핑"),
        description=i18n.description(
            "Check the bot's connection and latency.", "봇의 연결 상태와 지연 시간을 확인합니다."
        ),
    )
    async def ping(self, interaction: discord.Interaction) -> None:
        latency_ms = round(self.bot.latency * 1000)
        embed = discord.Embed(
            title="핑",
            description=f"봇이 정상적으로 연결되어 있어요. 🏓\n지연 시간: **{latency_ms}ms**",
            colour=0x8AC6D1,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(SocialCog(bot))
