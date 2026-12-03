"""랭킹·프로필·시즌 명령."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands, tasks

import access
import i18n
import ui

if TYPE_CHECKING:
    from main import TrickcalBot

log = logging.getLogger("trickcal.social")


class SocialCog(commands.Cog, name="소셜"):
    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot

    async def cog_unload(self) -> None:
        self.leaderboard_task.cancel()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if not self.leaderboard_task.is_running():
            self.leaderboard_task.start()
        try:
            await self.refresh_leaderboards()
        except Exception:
            log.exception("리더보드 초기 갱신 실패")

    @tasks.loop(minutes=10)
    async def leaderboard_task(self) -> None:
        await self.bot.wait_until_ready()
        try:
            await self.refresh_leaderboards()
        except Exception:
            log.exception("리더보드 자동 갱신 실패")

    async def _leaderboard_embed(self) -> discord.Embed:
        rows = await self.bot.db.combat_leaderboard(10)
        return ui.ranking_embed(
            rows,
            title="전투력 리더보드",
            footer="10분마다 자동 갱신 · 전투력 = 레벨 + 스킬 + 보드 + 장비",
        )

    async def _refresh_channel(
        self, channel: discord.TextChannel, message_id: int | None
    ) -> bool:
        embed = await self._leaderboard_embed()
        if message_id:
            try:
                message = await channel.fetch_message(int(message_id))
                await message.edit(embed=embed)
                return True
            except discord.NotFound:
                pass
            except discord.Forbidden:
                log.warning("리더보드 메시지 수정 권한 없음: %s", channel.id)
                return False
            except discord.HTTPException:
                log.exception("리더보드 메시지 수정 실패: %s", channel.id)
                return False
        try:
            message = await channel.send(embed=embed)
        except discord.Forbidden:
            log.warning("리더보드 채널 전송 권한 없음: %s", channel.id)
            return False
        await self.bot.db.update_guild_settings(
            channel.guild.id, leaderboard_message_id=message.id
        )
        return True

    async def refresh_leaderboards(self) -> None:
        for row in await self.bot.db.leaderboard_channels():
            channel = self.bot.get_channel(row["leaderboard_channel_id"])
            if not isinstance(channel, discord.TextChannel):
                continue
            await self._refresh_channel(channel, row.get("leaderboard_message_id"))

    @app_commands.command(
        name=i18n.command_name("ranking", "랭킹"),
        description=i18n.description(
            "Show the combat power ranking.", "종합 전투력 순위를 봅니다."
        ),
    )
    @app_commands.describe(limit="표시할 인원 (1~25)")
    async def ranking(
        self, interaction: discord.Interaction, limit: app_commands.Range[int, 1, 25] = 10
    ) -> None:
        rows = await self.bot.db.combat_leaderboard(limit)
        me = await self.bot.db.combat_rank(interaction.user.id)
        season = await self.bot.db.current_season()
        await interaction.response.send_message(
            embed=ui.ranking_embed(
                rows, title=f"전투력 랭킹 · 시즌 {season['number']}", me=me
            )
        )

    @app_commands.command(
        name=i18n.command_name("leaderboard", "리더보드"),
        description=i18n.description(
            "Show the combat power leaderboard.", "종합 전투력 순위를 봅니다."
        ),
    )
    @app_commands.describe(limit="표시할 인원 (1~25)")
    async def leaderboard(
        self, interaction: discord.Interaction, limit: app_commands.Range[int, 1, 25] = 10
    ) -> None:
        rows = await self.bot.db.combat_leaderboard(limit)
        me = await self.bot.db.combat_rank(interaction.user.id)
        await interaction.response.send_message(
            embed=ui.ranking_embed(rows, title="전투력 리더보드", me=me), ephemeral=True
        )

    @app_commands.command(
        name=i18n.command_name("leaderboard-channel", "리더보드채널"),
        description=i18n.description(
            "Set the channel where the power leaderboard is posted.",
            "전투력 리더보드를 자동 게시할 채널을 지정합니다.",
        ),
    )
    @app_commands.describe(channel="리더보드를 게시할 채널")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def leaderboard_channel(
        self, interaction: discord.Interaction, channel: discord.TextChannel
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        await self.bot.db.update_guild_settings(
            interaction.guild_id,
            leaderboard_channel_id=channel.id,
            leaderboard_message_id=None,
        )
        try:
            posted = await self._refresh_channel(channel, None)
        except discord.HTTPException:
            log.exception("리더보드 채널 초기 게시 실패: %s", channel.id)
            posted = False
        if not posted:
            await interaction.followup.send(
                "채널에 리더보드를 게시하지 못했어요. 봇의 채널 전송 권한을 확인해 주세요.",
                ephemeral=True,
            )
            return
        await interaction.followup.send(
            f"{channel.mention}에 전투력 리더보드를 게시했어요. 10분마다 자동 갱신됩니다.",
            ephemeral=True,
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
            value=(
                "`/돌파` · `/어사이드` · `/스킬` · `/장비강화` · "
                "`/장비랭크업` · `/내장비` · `/보드칠하기`"
            ),
            inline=False,
        )
        embed.add_field(
            name="5. 소셜",
            value="`/프로필` · `/랭킹` · `/리더보드` · `/시즌` · `/장비` · `/템검색` · `/꽃가루상점`",
            inline=False,
        )
        embed.add_field(
            name="운영 (관리자)",
            value="`/서버설정` · `/던전설정` · `/환영설정` · `/역할매핑` · `/리더보드채널`",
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
