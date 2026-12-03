"""사도 설정·스킬 명령.

유저 한 명이 곧 사도 한 명이므로 별도의 캐릭터 생성/선택 명령은 두지 않는다.
가입 시 온보딩 또는 `/사도설정`으로 역할군·성격만 바꾼다.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import discord
from discord import app_commands
from discord.ext import commands

import access
from config import settings
import economy
import gear
import i18n
import roles
import ui
from db import (
    GearLevelTooLow,
    InsufficientFunds,
    MaxGearEnhanceReached,
    MaxGearRankReached,
    MaxSkillLevelReached,
    SkillLevelCapped,
)

if TYPE_CHECKING:
    from main import TrickcalBot


def _display_name(interaction: discord.Interaction) -> str:
    name = (interaction.user.display_name or "").strip()
    return name[:20] or "사도"


GEAR_SLOT_CHOICES = [
    app_commands.Choice(name=f"{index}부위", value=index)
    for index in range(1, gear.GEAR_SLOT_COUNT + 1)
]


def _rank_up_preview_embed(state: dict[str, Any]) -> discord.Embed:
    """랭크업 전후 전투력과 비용을 보여 주는 확인 임베드."""
    rank = state["rank"]
    next_rank = rank + 1
    current_power = state["power"]
    next_power = gear.gear_power(next_rank, {})
    diff = next_power - current_power
    embed = discord.Embed(
        title=f"장비 랭크업 · RANK {rank} → {next_rank}",
        description="6부위를 다음 랭크 장비로 교체합니다. 강화는 초기화돼요.",
        colour=0x8AC6D1,
    )
    embed.add_field(
        name="장비 전투력",
        value=f"{current_power:,} → **{next_power:,}** ({diff:+,})",
        inline=False,
    )
    embed.add_field(
        name="비용",
        value=ui.cost_text(state["next_rank_cost"]),
        inline=True,
    )
    embed.add_field(
        name="강화 반환",
        value=ui.reward_text(state["refund"]) if state["refund"] else "없음",
        inline=True,
    )
    required_level = int(state.get("next_rank_level", 0) or 0)
    if required_level:
        level = int(state.get("level", 1))
        mark = "충족" if level >= required_level else f"부족 (현재 Lv.{level})"
        embed.add_field(
            name="필요 사도 레벨",
            value=f"Lv.{required_level} · {mark}",
            inline=True,
        )
    if diff < 0:
        embed.add_field(
            name="주의",
            value="지금 강화가 높아 랭크업 직후 전투력이 떨어질 수 있어요.",
            inline=False,
        )
    embed.set_footer(text="60초 안에 선택해 주세요")
    return embed


def _rank_up_result_embed(
    interaction: discord.Interaction,
    character: dict[str, Any],
    cost: dict[str, int],
    refund: dict[str, int],
    unlimited: bool,
) -> discord.Embed:
    rank = int(character["gear_rank"])
    embed = discord.Embed(
        title=f"장비 RANK {rank - 1} → {rank}",
        description=(
            f"{interaction.user.mention} 님의 장비 6부위가 "
            f"RANK {rank} 장비로 교체되었어요."
        ),
        colour=0x8AC6D1,
    )
    embed.add_field(
        name="사용한 재료",
        value="무한 지출 권한" if unlimited else ui.cost_text(cost),
        inline=True,
    )
    embed.add_field(
        name="장비 전투력",
        value=f"**{character['gear_power']:,}**",
        inline=True,
    )
    if refund:
        embed.add_field(
            name="강화 반환",
            value=f"{ui.reward_text(refund)} (강화 초기화)",
            inline=True,
        )
    embed.set_footer(text="랭크업하면 6부위 강화가 초기화됩니다")
    return embed


class GearRankUpView(discord.ui.View):
    """랭크업을 확인 버튼으로 한 번 더 묻는다."""

    def __init__(self, cog: "CharacterCog", user_id: int) -> None:
        super().__init__(timeout=60)
        self.cog = cog
        self.user_id = user_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "내 장비만 랭크업할 수 있어요.", ephemeral=True
            )
            return False
        return True

    async def _close(
        self, interaction: discord.Interaction, embed: discord.Embed
    ) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True
        self.stop()
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="랭크업", style=discord.ButtonStyle.danger)
    async def confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            character, _user, cost, refund = await self.cog.bot.db.upgrade_gear(
                self.user_id,
                unlimited=unlimited,
                level_gate=settings.gear_rank_level_gate,
            )
        except GearLevelTooLow as exc:
            await interaction.response.send_message(
                f"다음 랭크로 올리려면 사도 **Lv.{exc.required}**가 필요해요. "
                f"(현재 Lv.{exc.level})",
                ephemeral=True,
            )
            return
        except InsufficientFunds as exc:
            await interaction.response.send_message(
                f"{economy.CURRENCY_NAMES[exc.currency]}이(가) 부족해요. "
                f"필요: **{exc.required:,}** · 보유: **{exc.owned:,}**",
                ephemeral=True,
            )
            return
        except MaxGearRankReached:
            await interaction.response.send_message(
                "장비가 이미 최대 랭크예요.", ephemeral=True
            )
            return
        await self._close(
            interaction,
            _rank_up_result_embed(interaction, character, cost, refund, unlimited),
        )

    @discord.ui.button(label="취소", style=discord.ButtonStyle.secondary)
    async def cancel(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._close(
            interaction,
            discord.Embed(
                title="장비 랭크업 취소",
                description="랭크업을 하지 않았어요.",
                colour=0x95A5A6,
            ),
        )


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
            "Upgrade your skill with gold and marshmallows.",
            "골드와 마시멜로로 스킬 레벨을 올립니다.",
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

        cap = economy.skill_level_cap(character.get("aside_level", 1))
        if character["skill_level"] >= cap:
            await interaction.response.send_message(
                f"스킬이 지금 상한(**Lv.{cap}**)이에요. "
                f"어사이드 **Lv.{economy.skill_required_aside(cap + 1)}**를 올리면 "
                f"Lv.{cap + 1}까지 열려요.",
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
                f"재화가 부족해요. 필요: {ui.cost_text(cost)}\n"
                f"부족한 재화: {economy.CURRENCY_NAMES[exc.currency]} "
                f"({exc.owned:,} / {exc.required:,})",
                ephemeral=True,
            )
            return
        except MaxSkillLevelReached:
            await interaction.response.send_message("스킬이 이미 최대 레벨이에요.", ephemeral=True)
            return
        except SkillLevelCapped as exc:
            await interaction.response.send_message(
                f"스킬이 지금 상한(**Lv.{exc.cap}**)이에요. "
                f"어사이드 **Lv.{exc.required_aside}**를 올리면 "
                f"Lv.{exc.cap + 1}까지 열려요.",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title=f"스킬 Lv.{updated['skill_level']}",
            description=f"{interaction.user.mention} 님의 스킬이 강화되었어요.",
            colour=0xB8A0F7,
        )
        embed.add_field(name="사용한 재화", value=ui.cost_text(cost), inline=True)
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
        name=i18n.command_name("my-gear", "내장비"),
        description=i18n.description(
            "Show your six gear pieces and enhancement levels.",
            "내 사도의 장비 6부위와 강화 상태를 확인합니다.",
        ),
    )
    @app_commands.guild_only()
    async def my_gear(self, interaction: discord.Interaction) -> None:
        state = await self.bot.db.gear_state(
            interaction.user.id, level_gate=settings.gear_rank_level_gate
        )
        await interaction.response.send_message(embed=ui.gear_embed(state), ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("gear-upgrade", "장비강화"),
        description=i18n.description(
            "Enhance one of your six gear pieces with refined stones and gold.",
            "제련석과 골드로 장비 6부위 중 한 부위를 강화합니다.",
        ),
    )
    @app_commands.describe(slot="강화할 부위 (1~6)")
    @app_commands.choices(slot=GEAR_SLOT_CHOICES)
    @app_commands.checks.cooldown(2, 5.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.guild_only()
    async def gear_upgrade(self, interaction: discord.Interaction, slot: int) -> None:
        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            state, part, cost = await self.bot.db.enhance_gear(
                interaction.user.id, slot, unlimited=unlimited
            )
        except MaxGearEnhanceReached:
            await interaction.response.send_message(
                f"{slot}부위는 이미 최대 강화(+{economy.MAX_GEAR_ENHANCE})예요.",
                ephemeral=True,
            )
            return
        except InsufficientFunds as exc:
            await interaction.response.send_message(
                f"{economy.CURRENCY_NAMES[exc.currency]}이(가) 부족해요. "
                f"필요: **{exc.required:,}** · 보유: **{exc.owned:,}**",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title=f"장비 강화 · {part['name']} +{part['enhance']}",
            description=f"{interaction.user.mention} 님의 {part['name']}이(가) 강화되었어요.",
            colour=0x8AC6D1,
        )
        embed.add_field(
            name="사용한 재료",
            value="무한 지출 권한" if unlimited else ui.cost_text(cost),
            inline=True,
        )
        embed.add_field(
            name="부위 전투력",
            value=f"**{part['power']:,}**",
            inline=True,
        )
        embed.set_footer(text="장비는 6부위를 각각 +5까지 강화할 수 있어요")
        await interaction.response.send_message(embeds=[embed, ui.gear_embed(state)])

    @app_commands.command(
        name=i18n.command_name("gear-rankup", "장비랭크업"),
        description=i18n.description(
            "Raise all six gear pieces to the next rank.",
            "장비 6부위를 다음 랭크로 한 번에 올립니다.",
        ),
    )
    @app_commands.checks.cooldown(2, 5.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.guild_only()
    async def gear_rank_up(self, interaction: discord.Interaction) -> None:
        state = await self.bot.db.gear_state(
            interaction.user.id, level_gate=settings.gear_rank_level_gate
        )
        if state["next_rank_cost"] is None:
            await interaction.response.send_message(
                f"장비가 이미 최대 랭크(**RANK {economy.MAX_GEAR_RANK}**)예요.",
                ephemeral=True,
            )
            return
        required = int(state.get("next_rank_level", 0) or 0)
        if state["level"] < required:
            await interaction.response.send_message(
                f"다음 랭크(**RANK {state['rank'] + 1}**)로 올리려면 "
                f"사도 **Lv.{required}**가 필요해요. (현재 Lv.{state['level']})\n"
                "채팅으로 경험치를 모아 레벨을 올리고, 성급 상한에 막혔다면 "
                "`/돌파`로 성급을 올려 주세요.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=_rank_up_preview_embed(state),
            view=GearRankUpView(self, interaction.user.id),
            ephemeral=True,
        )


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(CharacterCog(bot))
