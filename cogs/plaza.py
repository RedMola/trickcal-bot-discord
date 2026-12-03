"""모여라 사도 — 빛과 호루라기로 광장 스탯을 올린다."""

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

STAT_CHOICES = [
    app_commands.Choice(name=stat.name, value=stat.key)
    for stat in economy.PLAZA_STATS
]


class PlazaCog(commands.Cog, name="모여라 사도"):
    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot

    @app_commands.command(
        name=i18n.command_name("plaza", "모여라사도"),
        description=i18n.description(
            "Show the apostles gathered in your plaza.",
            "모여라 사도(빛나라 사도) 현황을 확인합니다.",
        ),
    )
    async def plaza(self, interaction: discord.Interaction) -> None:
        state = await self.bot.db.plaza_state(interaction.user.id)
        await interaction.response.send_message(embed=ui.plaza_embed(state))

    @app_commands.command(
        name=i18n.command_name("plaza-light", "빛레벨업"),
        description=i18n.description(
            "Spend light to raise a plaza stat.",
            "빛을 써서 광장 스탯 레벨을 올립니다.",
        ),
    )
    @app_commands.describe(stat="올릴 스탯")
    @app_commands.choices(stat=STAT_CHOICES)
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def light(
        self, interaction: discord.Interaction, stat: app_commands.Choice[str]
    ) -> None:
        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            state, cost = await self.bot.db.plaza_level_up(
                interaction.user.id, stat.value, unlimited=unlimited
            )
        except db.PlazaMaxLevelReached:
            await interaction.response.send_message(
                f"**{stat.name}** 광장은 이미 최대 레벨(Lv.{economy.PLAZA_MAX_LEVEL})이에요.",
                ephemeral=True,
            )
            return
        except db.InsufficientFunds as error:
            await interaction.response.send_message(
                f"{economy.CURRENCY_NAMES[error.currency]}이(가) 부족해요. "
                f"필요 **{error.required:,}** · 보유 **{error.owned:,}**",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            content=f"{stat.name} +1 레벨 · {ui.cost_text(cost)} 사용",
            embed=ui.plaza_embed(state),
        )

    @app_commands.command(
        name=i18n.command_name("plaza-shine", "빛나라"),
        description=i18n.description(
            "Designate a shining stat that receives double bonus.",
            "호루라기로 빛나라 사도를 정해 보너스를 2배로 받습니다.",
        ),
    )
    @app_commands.describe(stat="빛나라 사도로 정할 스탯")
    @app_commands.choices(stat=STAT_CHOICES)
    @app_commands.checks.cooldown(1, 5.0, key=lambda i: (i.guild_id, i.user.id))
    async def shine(
        self, interaction: discord.Interaction, stat: app_commands.Choice[str]
    ) -> None:
        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            state, cost = await self.bot.db.plaza_shine(
                interaction.user.id, stat.value, unlimited=unlimited
            )
        except db.PlazaAlreadyShining:
            await interaction.response.send_message(
                f"**{stat.name}**은(는) 이미 빛나라 사도예요.", ephemeral=True
            )
            return
        except db.InsufficientFunds as error:
            await interaction.response.send_message(
                f"{economy.CURRENCY_NAMES[error.currency]}이(가) 부족해요. "
                f"필요 **{error.required:,}** · 보유 **{error.owned:,}**",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            content=(
                f"✨ **{stat.name}**이(가) 빛나라 사도가 되었어요!"
                f" ({ui.cost_text(cost)} 사용)"
            ),
            embed=ui.plaza_embed(state),
        )


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(PlazaCog(bot))
