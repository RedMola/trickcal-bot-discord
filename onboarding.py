"""가입한 유저가 자신의 사도 역할군·성격을 고르는 온보딩 UI."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord

import economy
import roles

if TYPE_CHECKING:
    from main import TrickcalBot

log = logging.getLogger("trickcal.onboarding")


def display_name(member: discord.Member) -> str:
    """디스코드 표시 이름을 사도 이름으로 쓴다 (DB 제한 20자)."""
    name = (member.display_name or "").strip()
    return name[:20] or "사도"


async def _apply_setup(
    bot: "TrickcalBot", member: discord.Member, **fields: str
) -> tuple[dict, list[str]]:
    character, _ = await bot.db.update_apostle(
        member.id, name=display_name(member), **fields
    )
    notes = await roles.sync_character_roles(member, character, db=bot.db)
    return character, notes


class RoleClassSelect(discord.ui.Select):
    def __init__(self, bot: "TrickcalBot", member: discord.Member) -> None:
        self.bot = bot
        self.member = member
        super().__init__(
            placeholder="역할군 선택",
            options=[
                discord.SelectOption(label=name, description=description)
                for name, description in economy.CHARACTER_CLASSES.items()
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.member.id:
            await interaction.response.send_message(
                "본인만 사도 설정을 바꿀 수 있어요.", ephemeral=True
            )
            return
        try:
            character, notes = await _apply_setup(
                self.bot, self.member, role_class=self.values[0]
            )
        except Exception:
            log.exception("역할군 설정 실패: %s", self.member.id)
            await interaction.response.send_message(
                "설정 저장 중 오류가 발생했어요. `/사도설정`으로 다시 시도해 주세요.",
                ephemeral=True,
            )
            return
        embed = discord.Embed(
            title="사도 설정",
            description=(
                f"역할군 **{character['role_class']}** · 성격 **{character['personality']}**"
            ),
            colour=0x8AC6D1,
        )
        if notes:
            embed.add_field(name="역할 안내", value="\n".join(notes), inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)


class PersonalitySelect(discord.ui.Select):
    def __init__(self, bot: "TrickcalBot", member: discord.Member) -> None:
        self.bot = bot
        self.member = member
        super().__init__(
            placeholder="성격 선택",
            options=[
                discord.SelectOption(label=name, description=description)
                for name, description in economy.CHARACTER_PERSONALITIES.items()
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.member.id:
            await interaction.response.send_message(
                "본인만 사도 설정을 바꿀 수 있어요.", ephemeral=True
            )
            return
        try:
            character, notes = await _apply_setup(
                self.bot, self.member, personality=self.values[0]
            )
        except Exception:
            log.exception("성격 설정 실패: %s", self.member.id)
            await interaction.response.send_message(
                "설정 저장 중 오류가 발생했어요. `/사도설정`으로 다시 시도해 주세요.",
                ephemeral=True,
            )
            return
        embed = discord.Embed(
            title="사도 설정",
            description=(
                f"역할군 **{character['role_class']}** · 성격 **{character['personality']}**"
            ),
            colour=0xF7A8B8,
        )
        if notes:
            embed.add_field(name="역할 안내", value="\n".join(notes), inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)


class ApostleSetupView(discord.ui.View):
    def __init__(self, bot: "TrickcalBot", member: discord.Member) -> None:
        super().__init__(timeout=1800)
        self.add_item(RoleClassSelect(bot, member))
        self.add_item(PersonalitySelect(bot, member))


async def send_onboarding(
    bot: "TrickcalBot", member: discord.Member, channel: discord.TextChannel
) -> None:
    embed = discord.Embed(
        title="사도 설정",
        description=(
            f"{member.mention}님, 환영해요! 🎀\n"
            "아래에서 **역할군**과 **성격**을 골라 주세요. "
            "고른 내용은 디스코드 역할에도 바로 반영됩니다.\n"
            "나중에 `/사도설정`으로 언제든 바꿀 수 있어요."
        ),
        colour=0xF7A8B8,
    )
    await channel.send(embed=embed, view=ApostleSetupView(bot, member))
