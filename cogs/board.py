"""크레용 보드 — 크레용으로 이용권을 열고 주사위를 굴려 칸마다 보상을 받는다."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

import access
import db
import economy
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
            "Show the crayon board.", "크레용 보드 현황과 이용권을 확인합니다."
        ),
    )
    async def board(self, interaction: discord.Interaction) -> None:
        state = await self.bot.db.board_state(interaction.user.id)
        await interaction.response.send_message(embed=ui.board_embed(state))

    @app_commands.command(
        name=i18n.command_name("board-open", "보드열기"),
        description=i18n.description(
            "Open the board with crayons.", "크레용을 써서 보드 이용권을 삽니다."
        ),
    )
    @app_commands.describe(quantity="살 이용권 수 (1~5장)")
    @app_commands.checks.cooldown(3, 5.0, key=lambda i: (i.guild_id, i.user.id))
    async def open_board(
        self,
        interaction: discord.Interaction,
        quantity: app_commands.Range[int, 1, 5] = 1,
    ) -> None:
        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            state = await self.bot.db.buy_board_ticket(
                interaction.user.id, quantity, unlimited=unlimited
            )
        except db.InsufficientFunds as error:
            await interaction.response.send_message(
                f"크레용이 부족해요. 필요 **{error.required:,}** · 보유 **{error.owned:,}**",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title="보드 열기",
            description=(
                f"이용권 **{quantity}장**을 샀어요 · "
                f"크레용 {ui.format_number(economy.BOARD_ENTRY_COST['crayon'] * quantity)} 사용\n"
                f"보유 이용권 **{state['tickets']}장** · `/보드굴리기`로 주사위를 굴려요."
            ),
            colour=0x9B8CFF,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("board-roll", "보드굴리기"),
        description=i18n.description(
            "Roll the dice on the crayon board.", "이용권 1장으로 주사위를 굴려 보드를 진행합니다."
        ),
    )
    @app_commands.checks.cooldown(3, 5.0, key=lambda i: (i.guild_id, i.user.id))
    async def roll(self, interaction: discord.Interaction) -> None:
        try:
            result = await self.bot.db.roll_board(interaction.user.id)
        except db.BoardTicketMissing:
            await interaction.response.send_message(
                "보드 이용권이 없어요. `/보드열기`로 크레용을 써서 먼저 열어 주세요.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(embed=ui.board_roll_embed(result))


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(BoardCog(bot))
