"""사도 보드 — 크레용(크레파스)으로 칸을 칠해 스탯을 올린다."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

import access
import db
import i18n
import ui

if TYPE_CHECKING:
    from main import TrickcalBot


class BoardCog(commands.Cog, name="보드"):
    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot

    @app_commands.command(
        name=i18n.command_name("board", "보드"),
        description=i18n.description(
            "Show the growth board of your apostle.",
            "현재 사도의 보드와 스탯을 확인합니다.",
        ),
    )
    async def board(self, interaction: discord.Interaction) -> None:
        state = await self.bot.db.board_state(interaction.user.id)
        await interaction.response.send_message(embed=ui.board_embed(state))

    @app_commands.command(
        name=i18n.command_name("board-ranking", "보드랭킹"),
        description=i18n.description(
            "Show the board power leaderboard.",
            "서버에서 보드 전투력이 높은 순위를 봅니다.",
        ),
    )
    @app_commands.describe(limit="표시할 인원 (1~25)")
    async def ranking(
        self,
        interaction: discord.Interaction,
        limit: app_commands.Range[int, 1, 25] = 10,
    ) -> None:
        rows = await self.bot.db.board_ranking(limit)
        me = await self.bot.db.board_rank(interaction.user.id)
        await interaction.response.send_message(
            embed=ui.board_ranking_embed(rows, me=me)
        )

    @app_commands.command(
        name=i18n.command_name("board-ranking", "보드랭킹"),
        description=i18n.description(
            "Show the board power leaderboard.",
            "서버에서 보드 전투력이 높은 순위를 봅니다.",
        ),
    )
    @app_commands.describe(limit="표시할 인원 (1~25)")
    async def ranking(
        self,
        interaction: discord.Interaction,
        limit: app_commands.Range[int, 1, 25] = 10,
    ) -> None:
        rows = await self.bot.db.board_ranking(limit)
        me = await self.bot.db.board_rank(interaction.user.id)
        await interaction.response.send_message(
            embed=ui.board_ranking_embed(rows, me=me)
        )

    @app_commands.command(
        name=i18n.command_name("board-paint", "보드칠하기"),
        description=i18n.description(
            "Paint the next board tile with a crayon.",
            "크레용으로 다음 보드 칸을 칠합니다.",
        ),
    )
    @app_commands.checks.cooldown(5, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def paint(self, interaction: discord.Interaction) -> None:
        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            state, node = await self.bot.db.paint_board(
                interaction.user.id, unlimited=unlimited
            )
        except db.BoardComplete:
            await interaction.response.send_message(
                "이 관문은 이미 다 칠했어요. `/보드관문`으로 다음 관문을 열어 주세요.",
                ephemeral=True,
            )
            return
        except db.InsufficientFunds as error:
            await interaction.response.send_message(
                f"크레용이 부족해요. 필요 **{error.required:,}** · 보유 **{error.owned:,}**",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(embed=ui.board_paint_embed(state, node))

    @app_commands.command(
        name=i18n.command_name("board-gate", "보드관문"),
        description=i18n.description(
            "Open the next gate of the board.",
            "현재 관문을 다 칠한 뒤 다음 관문을 엽니다.",
        ),
    )
    async def gate(self, interaction: discord.Interaction) -> None:
        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            state, gate, cost = await self.bot.db.open_board_gate(
                interaction.user.id, unlimited=unlimited
            )
        except db.BoardGateLocked:
            await interaction.response.send_message(
                "아직 현재 관문을 다 칠하지 않았어요. `/보드칠하기`로 칸을 먼저 채워 주세요.",
                ephemeral=True,
            )
            return
        except db.BoardComplete:
            await interaction.response.send_message(
                "마지막 관문까지 완성했어요! 🎉", ephemeral=True
            )
            return
        except db.InsufficientFunds as error:
            await interaction.response.send_message(
                f"재료가 부족해요. {error.currency} 필요 **{error.required:,}** · "
                f"보유 **{error.owned:,}**",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=ui.board_gate_embed(state, gate, cost)
        )


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(BoardCog(bot))
