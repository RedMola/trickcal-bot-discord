"""캐릭터 목록·선택·생성 명령."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

import access
import economy
import i18n
import roles
import ui
from db import (
    CharacterLimitReached,
    CharacterNameTaken,
    InsufficientFunds,
    UnknownItem,
)

if TYPE_CHECKING:
    from main import TrickcalBot


class CharacterCog(commands.Cog, name="캐릭터"):
    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot

    @app_commands.command(
        name=i18n.command_name("characters", "캐릭터"),
        description=i18n.description("List your characters.", "보유한 캐릭터 목록을 봅니다."),
    )
    async def characters(self, interaction: discord.Interaction) -> None:
        profile = await self.bot.db.get_profile(interaction.user.id)
        active_id = profile["character"]["id"]
        embed = discord.Embed(
            title="내 캐릭터",
            colour=0xF7A8B8,
            description=f"최대 {economy.MAX_CHARACTERS}개까지 보유할 수 있어요.",
        )
        for character in profile["characters"]:
            marker = "✅ " if character["id"] == active_id else ""
            embed.add_field(
                name=f"{marker}{character['name']}",
                value=(
                    f"`#{character['id']}` · Lv.{character['level']} · "
                    f"{ui.star_text(character['star'])} · 어사이드 Lv.{character['aside_level']}"
                ),
                inline=True,
            )
        embed.set_footer(text="`/캐릭터선택`으로 활성 캐릭터를 바꿔요")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("character-select", "캐릭터선택"),
        description=i18n.description("Switch your active character.", "활성 캐릭터를 바꿉니다."),
    )
    @app_commands.describe(character="캐릭터 번호 (`/캐릭터` 에서 확인)")
    async def character_select(
        self, interaction: discord.Interaction, character: int
    ) -> None:
        try:
            selected = await self.bot.db.set_active_character(interaction.user.id, character)
        except UnknownItem:
            await interaction.response.send_message(
                "내 캐릭터가 아니에요. `/캐릭터`에서 번호를 확인해 주세요.", ephemeral=True
            )
            return
        embed = discord.Embed(
            title=f"활성 캐릭터 · {selected['name']}",
            description=(
                f"Lv.{selected['level']} · {ui.star_text(selected['star'])} · "
                f"어사이드 Lv.{selected['aside_level']}"
            ),
            colour=0x8AC6D1,
        )
        note = await roles.sync_star_role(interaction.user, selected["star"])
        if note:
            embed.add_field(name="역할 안내", value=note, inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("character-create", "캐릭터생성"),
        description=i18n.description("Create a new character.", "새 캐릭터를 만듭니다."),
    )
    @app_commands.describe(name="새 캐릭터 이름 (1~20자)")
    @app_commands.checks.cooldown(1, 10.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.guild_only()
    async def character_create(self, interaction: discord.Interaction, name: str) -> None:
        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            character, user = await self.bot.db.create_character(
                interaction.user.id, name, unlimited=unlimited
            )
        except CharacterLimitReached:
            await interaction.response.send_message(
                f"캐릭터는 최대 **{economy.MAX_CHARACTERS}개**까지 보유할 수 있어요.", ephemeral=True
            )
            return
        except CharacterNameTaken:
            await interaction.response.send_message("같은 이름의 캐릭터가 이미 있어요.", ephemeral=True)
            return
        except InsufficientFunds as exc:
            await interaction.response.send_message(
                f"재화가 부족해요. 필요: {ui.cost_text(economy.CHARACTER_CREATE_COST)} · "
                f"부족한 재화: {economy.CURRENCY_NAMES[exc.currency]} ({exc.owned:,} / {exc.required:,})",
                ephemeral=True,
            )
            return
        except ValueError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return

        embed = discord.Embed(
            title=f"캐릭터 생성 · {character['name']}",
            description=f"사용한 재화: {ui.cost_text(economy.CHARACTER_CREATE_COST)}",
            colour=0xF7A8B8,
        )
        note = await roles.sync_star_role(interaction.user, character["star"])
        if note:
            embed.add_field(name="역할 안내", value=note, inline=False)
        await interaction.response.send_message(
            embeds=[embed, ui.wallet_embed(user, character, title="현재 상태", unlimited=unlimited)]
        )


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(CharacterCog(bot))
