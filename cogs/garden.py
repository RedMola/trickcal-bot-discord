"""캬롯의 정원 — 씨앗을 심고 시간이 지나면 수확한다."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

import db
import economy
import i18n
import ui

if TYPE_CHECKING:
    from main import TrickcalBot


def _crop_label(crop: economy.Crop) -> str:
    grown = ui.duration_text(crop.grow_seconds)
    return f"{crop.emoji} {crop.name} · {crop.seed_cost:,}골드 · {grown}"


CROP_CHOICES = [
    app_commands.Choice(name=_crop_label(crop), value=crop.key) for crop in economy.GARDEN_CROPS
]


class GardenCog(commands.Cog, name="정원"):
    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot

    @app_commands.command(
        name=i18n.command_name("garden", "정원"),
        description=i18n.description(
            "Show the plots of your garden.", "캬롯의 정원 상태를 확인합니다."
        ),
    )
    async def garden(self, interaction: discord.Interaction) -> None:
        plots = await self.bot.db.garden_plots(interaction.user.id)
        await interaction.response.send_message(embed=ui.garden_embed(plots))

    @app_commands.command(
        name=i18n.command_name("garden-plant", "정원심기"),
        description=i18n.description(
            "Plant a seed in an empty plot.", "빈 밭에 씨앗을 심습니다."
        ),
    )
    @app_commands.describe(crop="심을 작물")
    @app_commands.choices(crop=CROP_CHOICES)
    async def plant(self, interaction: discord.Interaction, crop: str) -> None:
        try:
            plot = await self.bot.db.plant_crop(interaction.user.id, crop)
        except db.GardenFull:
            await interaction.response.send_message(
                "정원이 가득 찼어요. `/정원수확`으로 다 자란 작물을 먼저 거둬 주세요.",
                ephemeral=True,
            )
            return
        except db.InsufficientFunds as error:
            await interaction.response.send_message(
                f"골드가 부족해요. 필요 **{error.required:,}** · 보유 **{error.owned:,}**",
                ephemeral=True,
            )
            return

        planted = economy.GARDEN_BY_KEY[plot["crop_key"]]
        embed = discord.Embed(
            title=f"{planted.emoji} {planted.name}을 심었어요",
            description=(
                f"{plot['slot']}번 밭 · {ui.duration_text(planted.grow_seconds)} 뒤 수확\n"
                f"씨앗 값 **{planted.seed_cost:,}** 골드가 차감됐습니다."
            ),
            colour=0x8FD694,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("garden-harvest", "정원수확"),
        description=i18n.description(
            "Harvest every crop that has fully grown.", "다 자란 작물을 한 번에 수확합니다."
        ),
    )
    async def harvest(self, interaction: discord.Interaction) -> None:
        harvested = await self.bot.db.harvest_garden(interaction.user.id)
        if not harvested:
            await interaction.response.send_message(
                "아직 수확할 작물이 없어요. `/정원`에서 성장 상태를 확인해 주세요.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(embed=ui.garden_harvest_embed(harvested))


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(GardenCog(bot))
