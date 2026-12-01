"""상점 목록과 구매 명령."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

import access
import economy
import i18n
import ui
from db import InsufficientFunds, UnknownItem

if TYPE_CHECKING:
    from main import TrickcalBot


class ShopCog(commands.Cog, name="상점"):
    """상점 목록 조회와 아이템 구매."""

    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot

    async def item_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        items = await self.bot.db.list_items()
        needle = current.strip().lower()
        return [
            app_commands.Choice(
                name=(
                    f"{item['name']} · {item['price_amount']:,} "
                    f"{economy.CURRENCY_NAMES[item['price_currency']]}"
                ),
                value=str(item["id"]),
            )
            for item in items
            if needle in item["name"].lower()
        ][:25]

    @app_commands.command(
        name=i18n.ko_command_name("shop", "상점"),
        description="상점 아이템 목록을 봅니다.",
    )
    async def shop(self, interaction: discord.Interaction) -> None:
        items = await self.bot.db.list_items()
        await interaction.response.send_message(embed=ui.shop_embed(items))

    @app_commands.command(
        name=i18n.ko_command_name("buy", "구매"),
        description="상점 아이템을 구매합니다.",
    )
    @app_commands.describe(item="구매할 아이템")
    @app_commands.autocomplete(item=item_autocomplete)
    @app_commands.guild_only()
    async def buy(self, interaction: discord.Interaction, item: str) -> None:
        try:
            item_id = int(item)
        except ValueError:
            await interaction.response.send_message(
                "구매할 아이템을 목록에서 골라 주세요.", ephemeral=True
            )
            return

        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            purchased, user = await self.bot.db.purchase(
                interaction.user.id, item_id, unlimited=unlimited
            )
        except UnknownItem:
            await interaction.response.send_message(
                "없거나 판매가 끝난 아이템이에요. `/상점`에서 목록을 확인해 주세요.",
                ephemeral=True,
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

        if purchased["reward_kind"] == "xp":
            reward = f"경험치 **{purchased['reward_amount']:,}**"
        else:
            reward = (
                f"{economy.CURRENCY_NAMES[purchased['reward_currency']]} "
                f"**{purchased['reward_amount']:,}**"
            )

        embed = discord.Embed(
            title=f"{purchased['name']} 구매 완료",
            description=f"{reward}을 받았어요.",
            colour=0x8AC6D1,
        )
        embed.add_field(
            name="가격",
            value=(
                f"{economy.CURRENCY_NAMES[purchased['price_currency']]} "
                f"{purchased['price_amount']:,}"
            ),
            inline=True,
        )
        await interaction.response.send_message(
            embeds=[embed, ui.wallet_embed(user, title="현재 지갑", unlimited=unlimited)]
        )


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(ShopCog(bot))
