"""연회장 — 요리를 만들어 캐릭터에게 대접하고 호감도를 올린다."""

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


def _dish_label(dish: economy.Dish) -> str:
    return f"{dish.emoji} {dish.name} · 호감도 +{dish.affinity}"


DISH_CHOICES = [app_commands.Choice(name=_dish_label(dish), value=dish.key) for dish in economy.DISHES]


class BanquetCog(commands.Cog, name="연회장"):
    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot

    @app_commands.command(
        name=i18n.command_name("cook", "요리"),
        description=i18n.description(
            "Cook a dish for the banquet hall.", "연회장에서 쓸 요리를 만듭니다."
        ),
    )
    @app_commands.describe(dish="만들 요리 (비우면 요리법 목록)")
    @app_commands.choices(dish=DISH_CHOICES)
    @app_commands.checks.cooldown(4, 10.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.guild_only()
    async def cook(self, interaction: discord.Interaction, dish: str | None = None) -> None:
        stock = await self.bot.db.dish_stock(interaction.user.id)
        if dish is None:
            await interaction.response.send_message(embed=ui.recipes_embed(stock))
            return

        recipe = economy.DISH_BY_KEY[dish]
        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            stock, _user = await self.bot.db.cook(
                interaction.user.id, dish, unlimited=unlimited
            )
        except db.InsufficientFunds as exc:
            await interaction.response.send_message(
                f"재료가 부족해요. 필요: {ui.cost_text(recipe.costs)} · "
                f"부족: {economy.CURRENCY_NAMES[exc.currency]} ({exc.owned:,} / {exc.required:,})",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title=f"{recipe.emoji} {recipe.name} 완성",
            description=(
                f"재료 {ui.cost_text(recipe.costs)} 사용 · "
                f"보유 **{stock.get(recipe.key, 0)}개**\n"
                "`/연회`로 캐릭터에게 대접해 보세요."
            ),
            colour=0xE8B4B8,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("banquet", "연회"),
        description=i18n.description(
            "Serve a dish to a character.", "요리를 캐릭터에게 대접해 호감도를 올립니다."
        ),
    )
    @app_commands.describe(character="캐릭터 번호 (`/캐릭터` 에서 확인)", dish="대접할 요리")
    @app_commands.choices(dish=DISH_CHOICES)
    @app_commands.checks.cooldown(4, 10.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.guild_only()
    async def banquet(
        self, interaction: discord.Interaction, character: int, dish: str
    ) -> None:
        recipe = economy.DISH_BY_KEY[dish]
        try:
            updated, _user, rewards, levels = await self.bot.db.serve_dish(
                interaction.user.id, character, dish
            )
        except db.UnknownItem:
            await interaction.response.send_message(
                "내 캐릭터가 아니에요. `/캐릭터`에서 번호를 확인해 주세요.", ephemeral=True
            )
            return
        except db.DishMissing:
            await interaction.response.send_message(
                f"{recipe.emoji} **{recipe.name}** 이(가) 없어요. `/요리`로 먼저 만들어 주세요.",
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            embed=ui.banquet_embed(updated, recipe, rewards, levels)
        )

    @app_commands.command(
        name=i18n.command_name("affinity", "호감도"),
        description=i18n.description(
            "Show affinity of your characters.", "캐릭터별 호감도와 보유 요리를 봅니다."
        ),
    )
    @app_commands.checks.cooldown(2, 5.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.guild_only()
    async def affinity(self, interaction: discord.Interaction) -> None:
        profile = await self.bot.db.get_profile(interaction.user.id)
        stock = await self.bot.db.dish_stock(interaction.user.id)
        active_id = profile["character"]["id"]
        embed = discord.Embed(
            title="연회장",
            description=(
                f"호감도는 최대 **{economy.AFFINITY_MAX:,}** · "
                f"{economy.AFFINITY_LEVEL_STEP}마다 단계가 오릅니다."
            ),
            colour=0xE8B4B8,
        )
        for character in profile["characters"]:
            marker = "✅ " if character["id"] == active_id else ""
            embed.add_field(
                name=f"{marker}{character['name']}",
                value=f"`#{character['id']}` · {ui.affinity_text(character)}",
                inline=True,
            )
        dishes = "\n".join(
            f"{economy.DISH_BY_KEY[key].emoji} {economy.DISH_BY_KEY[key].name} ×{count}"
            for key, count in stock.items()
            if key in economy.DISH_BY_KEY
        )
        embed.add_field(name="보유 요리", value=dishes or "없음 · `/요리`로 만들어요", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(BanquetCog(bot))
