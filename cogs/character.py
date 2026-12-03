"""사도 설정·스킬 명령.

유저 한 명이 곧 사도 한 명이므로 별도의 캐릭터 생성/선택 명령은 두지 않는다.
가입 시 온보딩 또는 `/사도설정`으로 역할군·성격만 바꾼다.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

import access
import economy
import gear
import i18n
import roles
import ui
from db import InsufficientFunds, MaxGearRankReached, MaxSkillLevelReached

if TYPE_CHECKING:
    from main import TrickcalBot


def _display_name(interaction: discord.Interaction) -> str:
    name = (interaction.user.display_name or "").strip()
    return name[:20] or "사도"


class CharacterCog(commands.Cog, name="사도"):
    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot

    @app_commands.command(
        name=i18n.command_name("apostle-setup", "사도설정"),
        description=i18n.description(
            "Set your apostle role class and personality.",
            "내 사도의 역할군과 성격을 설정합니다.",
        ),
    )
    @app_commands.describe(
        role_class="역할군 (비우면 현재 설정 유지)",
        personality="성격 (비우면 현재 설정 유지)",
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
    @app_commands.guild_only()
    async def apostle_setup(
        self,
        interaction: discord.Interaction,
        role_class: str | None = None,
        personality: str | None = None,
    ) -> None:
        if role_class is None and personality is None:
            profile = await self.bot.db.get_profile(interaction.user.id)
            character = profile["character"]
            embed = discord.Embed(
                title="사도 설정",
                description=(
                    f"{ui.traits_text(character)}\n\n"
                    "`/사도설정 역할군:탱커 성격:활발`처럼 바꿀 수 있어요."
                ),
                colour=0xF7A8B8,
            )
            embed.set_footer(text="유저 한 명이 곧 사도 한 명이에요")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        try:
            character, _user = await self.bot.db.update_apostle(
                interaction.user.id,
                name=_display_name(interaction),
                role_class=role_class,
                personality=personality,
            )
        except ValueError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return

        notes = await roles.sync_character_roles(
            interaction.user, character, db=self.bot.db
        )
        embed = discord.Embed(
            title=f"사도 설정 · {character['name']}",
            description=ui.traits_text(character),
            colour=0xF7A8B8,
        )
        if notes:
            embed.add_field(name="역할 안내", value="\n".join(notes), inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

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

    @app_commands.command(
        name=i18n.command_name("gear-upgrade", "장비강화"),
        description=i18n.description(
            "Upgrade your gear rank with gold and crayons.",
            "골드와 크레용으로 장비 랭크를 올립니다.",
        ),
    )
    @app_commands.checks.cooldown(2, 5.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.guild_only()
    async def gear_upgrade(self, interaction: discord.Interaction) -> None:
        profile = await self.bot.db.get_profile(interaction.user.id)
        character = profile["character"]
        rank = int(character.get("gear_rank", 1))
        if rank >= economy.MAX_GEAR_RANK:
            await interaction.response.send_message(
                f"장비가 이미 최대 랭크(**RANK {economy.MAX_GEAR_RANK}**)예요.",
                ephemeral=True,
            )
            return

        cost = economy.gear_upgrade_cost(rank)
        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            updated, user, cost = await self.bot.db.upgrade_gear(
                interaction.user.id, unlimited=unlimited
            )
        except InsufficientFunds as exc:
            label = "골드" if exc.currency == "gold" else "크레용"
            await interaction.response.send_message(
                f"{label}이(가) 부족해요. 필요: **{exc.required:,}** · 보유: **{exc.owned:,}**",
                ephemeral=True,
            )
            return
        except MaxGearRankReached:
            await interaction.response.send_message(
                "장비가 이미 최대 랭크예요.", ephemeral=True
            )
            return

        before = gear.gear_power_for_rank(rank)
        after = gear.gear_power_for_rank(int(updated["gear_rank"]))
        embed = discord.Embed(
            title=f"장비 RANK {rank} → {updated['gear_rank']}",
            description=f"{interaction.user.mention} 님의 장비가 강화되었어요.",
            colour=0x8AC6D1,
        )
        embed.add_field(
            name="사용한 재화",
            value=(
                "무한 지출 권한"
                if unlimited
                else f"골드 {cost['gold']:,} · 크레용 {cost['crayon']:,}"
            ),
            inline=False,
        )
        embed.add_field(
            name="장비 전투력",
            value=f"{before:,} → **{after:,}** (+{after - before:,})",
            inline=False,
        )
        embed.set_footer(text="장비 전투력은 랭크별 6부위 평균 능력치로 계산됩니다")
        await interaction.response.send_message(
            embeds=[
                embed,
                ui.wallet_embed(user, updated, title="현재 상태", unlimited=unlimited),
            ]
        )


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(CharacterCog(bot))
