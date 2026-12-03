"""트릭컬 장비·템 검색 명령."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

import gear
import i18n

if TYPE_CHECKING:
    from main import TrickcalBot

SLOT_CHOICES = [
    app_commands.Choice(name="무기", value="weapon"),
    app_commands.Choice(name="방어구", value="armor"),
    app_commands.Choice(name="장신구", value="accessory"),
]


class CodexCog(commands.Cog, name="도감"):
    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot
        self.catalog = gear.GearCatalog.load()

    async def apostle_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        return [
            app_commands.Choice(name=apostle["name"], value=apostle["key"])
            for apostle in self.catalog.suggest_apostles(current)
        ]

    async def item_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        return [
            app_commands.Choice(
                name=f"{self.catalog.slot_name(item['slot'])} · {item['name']} (R{item['rank']})",
                value=item["name"],
            )
            for item in self.catalog.suggest_items(current)
        ]

    @app_commands.command(
        name=i18n.command_name("gear", "장비"),
        description=i18n.description(
            "Show the six gear pieces for an apostle's rank.",
            "사도의 랭크별 장비 6부위를 확인합니다.",
        ),
    )
    @app_commands.describe(
        apostle="사도 (자동완성)",
        rank="랭크 (1~11, 비우면 표시 가능한 최고 랭크)",
    )
    @app_commands.autocomplete(apostle=apostle_autocomplete)
    async def gear(
        self,
        interaction: discord.Interaction,
        apostle: str,
        rank: app_commands.Range[int, 1, gear.MAX_RANK] | None = None,
    ) -> None:
        found = self.catalog.find_apostle(apostle)
        if found is None:
            await interaction.response.send_message(
                "해당 사도를 찾지 못했어요. 자동완성에서 골라 주세요.", ephemeral=True
            )
            return

        shown_rank, refs = self.catalog.rank_row(found, rank)
        if not refs:
            await interaction.response.send_message(
                f"**{found['name']}**의 RANK {shown_rank} 장비 데이터가 없어요.",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title=f"장비 · {found['name']}",
            description=f"RANK **{shown_rank}** · 6부위",
            colour=0x8AC6D1,
        )
        for index, ref in enumerate(refs, start=1):
            item = self.catalog.item(ref)
            if item is None:
                embed.add_field(name=f"{index}. 알 수 없는 장비", value=f"`{ref}`", inline=False)
                continue
            embed.add_field(
                name=(
                    f"{index}. {self.catalog.slot_name(item['slot'])} · {item['name']}"
                ),
                value=self.catalog.stats_text(item),
                inline=False,
            )
        embed.set_footer(text=f"출처: {self.catalog.source} · {self.catalog.updated_at}")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("item-search", "템검색"),
        description=i18n.description(
            "Search Trickcal gear by name.", "이름으로 트릭컬 장비를 검색합니다."
        ),
    )
    @app_commands.describe(
        query="장비 이름 일부",
        rank="랭크 (1~11, 선택)",
        slot="부위 (선택)",
    )
    @app_commands.choices(slot=SLOT_CHOICES)
    @app_commands.autocomplete(query=item_autocomplete)
    async def item_search(
        self,
        interaction: discord.Interaction,
        query: str,
        rank: app_commands.Range[int, 1, gear.MAX_RANK] | None = None,
        slot: str | None = None,
    ) -> None:
        matches = self.catalog.search(query, rank=rank, slot=slot, limit=5)
        if not matches:
            await interaction.response.send_message(
                "검색 결과가 없어요. 장비 이름 일부를 다시 입력해 주세요.", ephemeral=True
            )
            return

        embed = discord.Embed(
            title=f"템 검색 · {query}",
            description=f"검색 결과 **{len(matches)}건**",
            colour=0xF7A8B8,
        )
        for item in matches:
            users = self.catalog.users_of(item)
            value = self.catalog.stats_text(item)
            if users:
                value += "\n사용 사도: " + ", ".join(users[:3])
                if len(users) > 3:
                    value += f" 외 {len(users) - 3}명"
            embed.add_field(
                name=(
                    f"{self.catalog.slot_name(item['slot'])} · {item['name']} "
                    f"(RANK {item['rank']})"
                ),
                value=value,
                inline=False,
            )
        embed.set_footer(text=f"출처: {self.catalog.source} · {self.catalog.updated_at}")
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(CodexCog(bot))
