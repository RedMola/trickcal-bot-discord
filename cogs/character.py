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
    InsufficientFunds,
    MaxSkillLevelReached,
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
                    f"{ui.star_text(character['star'])} · {ui.aside_text(character)}\n"
                    f"{ui.traits_text(character)}\n"
                    f"{ui.skill_text(character)}"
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
                f"{ui.aside_text(selected)}\n{ui.traits_text(selected)}"
            ),
            colour=0x8AC6D1,
        )
        notes = await roles.sync_character_roles(interaction.user, selected, db=self.bot.db)
        if notes:
            embed.add_field(name="역할 안내", value="\n".join(notes), inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("character-create", "캐릭터생성"),
        description=i18n.description("Create a new character.", "새 캐릭터를 만듭니다."),
    )
    @app_commands.describe(
        name="새 캐릭터 이름 (1~20자)",
        role_class="역할군 — 고른 역할군으로 디스코드 역할이 지급돼요",
        aside_name="어사이드 이름 (최대 20자, 5성에서 해금)",
        personality="캐릭터 성격",
    )
    @app_commands.choices(
        role_class=[
            app_commands.Choice(name=f"{key} · {desc}", value=key)
            for key, desc in economy.CHARACTER_CLASSES.items()
        ],
        personality=[
            app_commands.Choice(name=f"{key} · {desc}", value=key)
            for key, desc in economy.CHARACTER_PERSONALITIES.items()
        ],
    )
    @app_commands.checks.cooldown(1, 10.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.guild_only()
    async def character_create(
        self,
        interaction: discord.Interaction,
        name: str,
        role_class: str = economy.DEFAULT_CLASS,
        aside_name: str = "",
        personality: str = economy.DEFAULT_PERSONALITY,
    ) -> None:
        try:
            character, user = await self.bot.db.create_character(
                interaction.user.id,
                name,
                role_class=role_class,
                aside_name=aside_name,
                personality=personality,
            )
        except ValueError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return

        unlimited = access.has_unlimited_currency(interaction.user)
        embed = discord.Embed(
            title=f"캐릭터 설정 · {character['name']}",
            description=f"{ui.traits_text(character)}\n{ui.aside_text(character)}",
            colour=0xF7A8B8,
        )
        notes = await roles.sync_character_roles(interaction.user, character, db=self.bot.db)
        if notes:
            embed.add_field(name="역할 안내", value="\n".join(notes), inline=False)
        await interaction.response.send_message(
            embeds=[embed, ui.wallet_embed(user, character, title="현재 상태", unlimited=unlimited)]
        )


    @app_commands.command(
        name=i18n.command_name("skill", "스킬"),
        description=i18n.description(
            "Upgrade your skill with marshmallows.", "마시멜로로 스킬 레벨을 올립니다."
        ),
    )
    @app_commands.checks.cooldown(2, 5.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.guild_only()
    async def skill(self, interaction: discord.Interaction) -> None:
        profile = await self.bot.db.get_profile(interaction.user.id)
        character = profile["character"]
        if character["skill_level"] >= economy.MAX_SKILL_LEVEL:
            await interaction.response.send_message(
                f"스킬이 이미 최대 레벨(**Lv.{economy.MAX_SKILL_LEVEL}**)이에요.",
                ephemeral=True,
            )
            return

        cost = economy.skill_cost(character["skill_level"])
        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            updated, user = await self.bot.db.level_up_skill(
                interaction.user.id, unlimited=unlimited
            )
        except InsufficientFunds as exc:
            await interaction.response.send_message(
                f"마시멜로가 부족해요. 필요: **{cost['marshmallow']:,}** · 보유: **{exc.owned:,}**",
                ephemeral=True,
            )
            return
        except MaxSkillLevelReached:
            await interaction.response.send_message("스킬이 이미 최대 레벨이에요.", ephemeral=True)
            return

        embed = discord.Embed(
            title=f"스킬 Lv.{updated['skill_level']}",
            description=f"{interaction.user.mention} 님의 스킬이 강화되었어요.",
            colour=0xB8A0F7,
        )
        embed.add_field(name="사용한 마시멜로", value=f"{cost['marshmallow']:,}", inline=True)
        embed.add_field(
            name="경험치 보너스",
            value=f"+{economy.skill_bonus_pct(updated['skill_level'])}%",
            inline=True,
        )
        embed.set_footer(text="스킬은 채팅 경험치 획득량을 늘려 줍니다")
        await interaction.response.send_message(
            embeds=[embed, ui.wallet_embed(user, updated, title="현재 상태", unlimited=unlimited)]
        )


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(CharacterCog(bot))
