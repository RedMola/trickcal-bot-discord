"""지갑·지급·돌파·어사이드 명령."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

import access
import economy
import i18n
import ui
from db import (
    InsufficientFunds,
    InvalidTransfer,
    MaxAsideLevelReached,
    MaxStarReached,
)

if TYPE_CHECKING:
    from main import TrickcalBot


CURRENCY_CHOICES = [
    app_commands.Choice(name=economy.CURRENCY_NAMES[key], value=key)
    for key in economy.CURRENCIES
]


def star_text(star: int) -> str:
    return "★" * star + "☆" * (economy.MAX_STAR - star)


class EconomyCog(commands.Cog, name="경제"):
    """지갑 확인, 관리자 지급, 성급 돌파, 어사이드 레벨업."""

    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot

    @app_commands.command(
        name=i18n.ko_command_name("wallet", "지갑"),
        description="내 지갑과 성장 상태를 확인합니다.",
    )
    async def wallet(self, interaction: discord.Interaction) -> None:
        user = await self.bot.db.get_user(interaction.user.id)
        unlimited = access.has_unlimited_currency(interaction.user)
        embed = ui.wallet_embed(
            user,
            title=f"{interaction.user.display_name} 님의 지갑",
            unlimited=unlimited,
        )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(
        name=i18n.ko_command_name("grant", "지급"),
        description="[관리자] 유저에게 재화를 지급합니다.",
    )
    @app_commands.describe(
        user="재화를 받을 유저",
        currency="지급할 재화",
        amount="지급 수량 (1 ~ 1,000,000)",
    )
    @app_commands.choices(currency=CURRENCY_CHOICES)
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def grant(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        currency: str,
        amount: app_commands.Range[int, 1, 1_000_000],
    ) -> None:
        updated = await self.bot.db.add_currency(user.id, currency, amount)
        given = f"{economy.CURRENCY_NAMES[currency]} **{amount:,}**"
        await interaction.response.send_message(
            f"{user.mention} 님에게 {given} 지급 완료!",
            embed=ui.wallet_embed(updated, title=f"{user.display_name} 님의 지갑"),
            ephemeral=True,
        )

    @app_commands.command(
        name=i18n.ko_command_name("breakthrough", "돌파"),
        description="크레용과 골드로 성급을 올려 레벨 상한을 높입니다.",
    )
    @app_commands.guild_only()
    async def breakthrough(self, interaction: discord.Interaction) -> None:
        user = await self.bot.db.get_user(interaction.user.id)
        if user["star"] >= economy.MAX_STAR:
            await interaction.response.send_message(
                "이미 **5성**이라 더 돌파할 수 없어요. 5성은 레벨 상한이 없습니다!",
                ephemeral=True,
            )
            return

        cost = economy.breakthrough_cost(user["star"]) or {}
        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            updated = await self.bot.db.breakthrough(
                interaction.user.id, unlimited=unlimited
            )
        except InsufficientFunds as exc:
            await interaction.response.send_message(
                f"재화가 부족해요. 필요: {ui.cost_text(cost)}\n"
                f"부족한 재화: {economy.CURRENCY_NAMES[exc.currency]} "
                f"({exc.owned:,} / {exc.required:,})",
                ephemeral=True,
            )
            return
        except MaxStarReached:
            await interaction.response.send_message("이미 5성이에요.", ephemeral=True)
            return

        cap = economy.max_level_for_star(updated["star"])
        cap_text = "무제한" if cap is None else f"Lv.{cap}"
        embed = discord.Embed(
            title=f"돌파 성공 · {star_text(updated['star'])}",
            description=f"{interaction.user.mention} 님의 레벨 상한이 **{cap_text}** 이 되었어요.",
            colour=0xF7A8B8,
        )
        embed.add_field(name="사용한 재화", value=ui.cost_text(cost), inline=False)
        await interaction.response.send_message(
            embeds=[embed, ui.wallet_embed(updated, title="현재 상태", unlimited=unlimited)]
        )

    @app_commands.command(
        name=i18n.ko_command_name("aside", "어사이드"),
        description="슈카롱으로 어사이드 레벨을 올립니다.",
    )
    @app_commands.guild_only()
    async def aside(self, interaction: discord.Interaction) -> None:
        user = await self.bot.db.get_user(interaction.user.id)
        if user["aside_level"] >= economy.MAX_ASIDE_LEVEL:
            await interaction.response.send_message(
                f"어사이드가 이미 최대 레벨(**Lv.{economy.MAX_ASIDE_LEVEL}**)이에요.",
                ephemeral=True,
            )
            return

        cost = economy.aside_cost(user["aside_level"])
        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            updated = await self.bot.db.level_up_aside(
                interaction.user.id, unlimited=unlimited
            )
        except InsufficientFunds as exc:
            await interaction.response.send_message(
                f"슈카롱이 부족해요. 필요: **{cost:,}** · 보유: **{exc.owned:,}**",
                ephemeral=True,
            )
            return
        except MaxAsideLevelReached:
            await interaction.response.send_message(
                "어사이드가 이미 최대 레벨이에요.", ephemeral=True
            )
            return

        embed = discord.Embed(
            title=f"어사이드 Lv.{updated['aside_level']}",
            description=f"{interaction.user.mention} 님의 어사이드가 강화되었어요.",
            colour=0x8AC6D1,
        )
        embed.add_field(name="사용한 슈카롱", value=f"{cost:,}", inline=True)
        await interaction.response.send_message(
            embeds=[embed, ui.wallet_embed(updated, title="현재 상태", unlimited=unlimited)]
        )


    @app_commands.command(
        name=i18n.ko_command_name("transfer", "송금"),
        description="다른 유저에게 재화를 보냅니다.",
    )
    @app_commands.describe(
        user="재화를 받을 유저",
        currency="보낼 재화",
        amount="보낼 수량 (1 ~ 1,000,000)",
    )
    @app_commands.choices(currency=CURRENCY_CHOICES)
    @app_commands.guild_only()
    async def transfer(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        currency: str,
        amount: app_commands.Range[int, 1, 1_000_000],
    ) -> None:
        if user.id == interaction.user.id:
            await interaction.response.send_message(
                "자기 자신에게는 보낼 수 없어요.", ephemeral=True
            )
            return
        if user.bot:
            await interaction.response.send_message(
                "봇에게는 보낼 수 없어요.", ephemeral=True
            )
            return

        # 재화를 찍어내는 무한 송금은 관리자 전용이다.
        unlimited = access.has_unlimited_transfer(interaction.user)
        try:
            sender, receiver = await self.bot.db.transfer(
                interaction.user.id, user.id, currency, amount, unlimited=unlimited
            )
        except InvalidTransfer:
            await interaction.response.send_message(
                "자기 자신에게는 보낼 수 없어요.", ephemeral=True
            )
            return
        except InsufficientFunds as exc:
            await interaction.response.send_message(
                f"재화가 부족해요. "
                f"{economy.CURRENCY_NAMES[exc.currency]} 필요 **{exc.required:,}** · "
                f"보유 **{exc.owned:,}**",
                ephemeral=True,
            )
            return

        name = economy.CURRENCY_NAMES[currency]
        embed = discord.Embed(
            title="송금 완료",
            description=(
                f"{interaction.user.mention} → {user.mention}\n"
                f"{name} **{amount:,}**"
            ),
            colour=0xF7A8B8,
        )
        sender_balance = "∞" if unlimited else f"{sender[currency]:,}"
        receiver_balance = "∞" if unlimited else f"{receiver[currency]:,}"
        embed.add_field(name="보낸 사람 잔액", value=f"{name} {sender_balance}", inline=True)
        embed.add_field(name="받는 사람 잔액", value=f"{name} {receiver_balance}", inline=True)
        await interaction.response.send_message(embed=embed)


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(EconomyCog(bot))
