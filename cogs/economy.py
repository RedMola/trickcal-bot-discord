"""지갑·내역·지급·회수·송금·성장·출석·퀘스트 명령."""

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
    AsideLocked,
    AttendanceAlreadyClaimed,
    InsufficientFunds,
    InvalidTransfer,
    MaxAsideLevelReached,
    MaxStarReached,
    QuestAlreadyClaimed,
    QuestNotCompleted,
)

if TYPE_CHECKING:
    from main import TrickcalBot

CURRENCY_CHOICES = [
    app_commands.Choice(name=economy.CURRENCY_NAMES[key], value=key) for key in economy.CURRENCIES
]
QUEST_CHOICES = [
    app_commands.Choice(name=quest.title, value=quest.key) for quest in economy.QUEST_TEMPLATES
]


class EconomyCog(commands.Cog, name="경제"):
    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot

    @app_commands.command(
        name=i18n.command_name("wallet", "지갑"),
        description=i18n.description("Show your wallet and growth.", "내 지갑과 성장 상태를 확인합니다."),
    )
    async def wallet(self, interaction: discord.Interaction) -> None:
        profile = await self.bot.db.get_profile(interaction.user.id)
        unlimited = access.has_unlimited_currency(interaction.user)
        await interaction.response.send_message(
            embed=ui.wallet_embed(
                profile["user"],
                profile["character"],
                title=f"{interaction.user.display_name} 님의 지갑",
                unlimited=unlimited,
            )
        )

    @app_commands.command(
        name=i18n.command_name("history", "내역"),
        description=i18n.description("Show your recent transactions.", "최근 거래 내역을 확인합니다."),
    )
    async def history(self, interaction: discord.Interaction) -> None:
        entries = await self.bot.db.history(interaction.user.id, 10)
        await interaction.response.send_message(embed=ui.history_embed(entries), ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("grant", "지급"),
        description=i18n.description("[Admin] Give currency to a member.", "[관리자] 유저에게 재화를 지급합니다."),
    )
    @app_commands.describe(user="재화를 받을 유저", currency="지급할 재화", amount="지급 수량 (1~1,000,000)")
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
        await self.bot.db.add_currency(
            user.id, currency, amount, kind="grant", detail=f"by {interaction.user.id}"
        )
        await self.bot.db.record_admin(
            interaction.user.id, "grant", user.id, f"{currency} {amount}"
        )
        profile = await self.bot.db.get_profile(user.id)
        await interaction.response.send_message(
            f"{user.mention} 님에게 {economy.CURRENCY_NAMES[currency]} **{amount:,}** 지급 완료!",
            embed=ui.wallet_embed(profile["user"], profile["character"], title=f"{user.display_name} 님의 지갑"),
            ephemeral=True,
        )

    @app_commands.command(
        name=i18n.command_name("revoke", "회수"),
        description=i18n.description("[Admin] Take currency from a member.", "[관리자] 유저의 재화를 회수합니다."),
    )
    @app_commands.describe(user="대상 유저", currency="회수할 재화", amount="회수 수량 (1~1,000,000)")
    @app_commands.choices(currency=CURRENCY_CHOICES)
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def revoke(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        currency: str,
        amount: app_commands.Range[int, 1, 1_000_000],
    ) -> None:
        try:
            updated = await self.bot.db.revoke_currency(
                user.id, currency, amount, interaction.user.id, "manual revoke"
            )
        except InsufficientFunds as exc:
            await interaction.response.send_message(
                f"{economy.CURRENCY_NAMES[exc.currency]}이 부족해요. 보유 **{exc.owned:,}**",
                ephemeral=True,
            )
            return
        profile = await self.bot.db.get_profile(user.id)
        await interaction.response.send_message(
            f"{user.mention} 님의 {economy.CURRENCY_NAMES[currency]} **{amount:,}** 회수 완료.",
            embed=ui.wallet_embed(updated, profile["character"], title="대상 지갑"),
            ephemeral=True,
        )

    @app_commands.command(
        name=i18n.command_name("transfer", "송금"),
        description=i18n.description("Send currency to another member.", "다른 유저에게 재화를 보냅니다."),
    )
    @app_commands.describe(user="재화를 받을 유저", currency="보낼 재화", amount="보낼 수량 (1~1,000,000)")
    @app_commands.choices(currency=CURRENCY_CHOICES)
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.guild_only()
    async def transfer(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        currency: str,
        amount: app_commands.Range[int, 1, 1_000_000],
    ) -> None:
        if user.id == interaction.user.id:
            await interaction.response.send_message("자기 자신에게는 보낼 수 없어요.", ephemeral=True)
            return
        if user.bot:
            await interaction.response.send_message("봇에게는 보낼 수 없어요.", ephemeral=True)
            return

        # 재화를 찍어내는 무한 송금은 관리자 전용이다.
        unlimited = access.has_unlimited_transfer(interaction.user)
        try:
            sender, receiver = await self.bot.db.transfer(
                interaction.user.id, user.id, currency, amount, unlimited=unlimited
            )
        except InvalidTransfer:
            await interaction.response.send_message("자기 자신에게는 보낼 수 없어요.", ephemeral=True)
            return
        except InsufficientFunds as exc:
            await interaction.response.send_message(
                f"재화가 부족해요. {economy.CURRENCY_NAMES[exc.currency]} 필요 **{exc.required:,}** · 보유 **{exc.owned:,}**",
                ephemeral=True,
            )
            return

        name = economy.CURRENCY_NAMES[currency]
        sender_balance = "∞" if unlimited else f"{sender[currency]:,}"
        embed = discord.Embed(
            title="송금 완료",
            description=f"{interaction.user.mention} → {user.mention}\n{name} **{amount:,}**",
            colour=0xF7A8B8,
        )
        embed.add_field(name="보낸 사람 잔액", value=f"{name} {sender_balance}", inline=True)
        embed.add_field(name="받는 사람 잔액", value=f"{name} {receiver[currency]:,}", inline=True)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(
        name=i18n.command_name("breakthrough", "돌파"),
        description=i18n.description(
            "Raise star grade with gold and certificates.",
            "골드와 교단·사도 증명서로 성급을 올립니다.",
        ),
    )
    @app_commands.checks.cooldown(2, 5.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.guild_only()
    async def breakthrough(self, interaction: discord.Interaction) -> None:
        profile = await self.bot.db.get_profile(interaction.user.id)
        character = profile["character"]
        if character["star"] >= economy.MAX_STAR:
            await interaction.response.send_message(
                "이미 **5성**이라 더 돌파할 수 없어요. 5성은 레벨 상한이 없습니다!", ephemeral=True
            )
            return

        cost = economy.breakthrough_cost(character["star"]) or {}
        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            updated, user = await self.bot.db.breakthrough(
                interaction.user.id, unlimited=unlimited
            )
        except InsufficientFunds as exc:
            await interaction.response.send_message(
                f"재화가 부족해요. 필요: {ui.cost_text(cost)}\n"
                f"부족한 재화: {economy.CURRENCY_NAMES[exc.currency]} ({exc.owned:,} / {exc.required:,})",
                ephemeral=True,
            )
            return
        except MaxStarReached:
            await interaction.response.send_message("이미 5성이에요.", ephemeral=True)
            return

        cap = economy.max_level_for_star(updated["star"])
        cap_text = "무제한" if cap is None else f"Lv.{cap}"
        embed = discord.Embed(
            title=f"돌파 성공 · {ui.star_text(updated['star'])}",
            description=f"{interaction.user.mention} 님의 레벨 상한이 **{cap_text}** 이 되었어요.",
            colour=0xF7A8B8,
        )
        embed.add_field(name="사용한 재화", value=ui.cost_text(cost), inline=False)
        note = await roles.sync_star_role(interaction.user, updated["star"], db=self.bot.db)
        if note:
            embed.add_field(name="역할 안내", value=note, inline=False)
        await interaction.response.send_message(
            embeds=[embed, ui.wallet_embed(user, updated, title="현재 상태", unlimited=unlimited)]
        )

    @app_commands.command(
        name=i18n.command_name("aside", "어사이드"),
        description=i18n.description("Level up aside with shukaron.", "슈카롱으로 어사이드 레벨을 올립니다."),
    )
    @app_commands.checks.cooldown(2, 5.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.guild_only()
    async def aside(self, interaction: discord.Interaction) -> None:
        profile = await self.bot.db.get_profile(interaction.user.id)
        character = profile["character"]
        if character["star"] < economy.ASIDE_UNLOCK_STAR:
            await interaction.response.send_message(
                f"어사이드는 **{economy.ASIDE_UNLOCK_STAR}성**부터 열려요. "
                f"`/돌파`로 성급을 올려 주세요. (현재 {ui.star_text(character['star'])})",
                ephemeral=True,
            )
            return
        if character["aside_level"] >= economy.MAX_ASIDE_LEVEL:
            await interaction.response.send_message(
                f"어사이드가 이미 최대 레벨(**Lv.{economy.MAX_ASIDE_LEVEL}**)이에요.", ephemeral=True
            )
            return

        cost = economy.aside_cost(character["aside_level"])
        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            updated, user = await self.bot.db.level_up_aside(
                interaction.user.id, unlimited=unlimited
            )
        except InsufficientFunds as exc:
            await interaction.response.send_message(
                f"슈카롱이 부족해요. 필요: **{cost:,}** · 보유: **{exc.owned:,}**", ephemeral=True
            )
            return
        except AsideLocked:
            await interaction.response.send_message(
                f"어사이드는 **{economy.ASIDE_UNLOCK_STAR}성**부터 열려요.", ephemeral=True
            )
            return
        except MaxAsideLevelReached:
            await interaction.response.send_message("어사이드가 이미 최대 레벨이에요.", ephemeral=True)
            return

        embed = discord.Embed(
            title=f"어사이드 Lv.{updated['aside_level']}",
            description=f"{interaction.user.mention} 님의 어사이드가 강화되었어요.",
            colour=0x8AC6D1,
        )
        embed.add_field(name="사용한 슈카롱", value=f"{cost:,}", inline=True)
        await interaction.response.send_message(
            embeds=[embed, ui.wallet_embed(user, updated, title="현재 상태", unlimited=unlimited)]
        )

    @app_commands.command(
        name=i18n.command_name("attendance", "출석"),
        description=i18n.description("Claim your daily attendance reward.", "오늘의 출석 보상을 받습니다."),
    )
    @app_commands.checks.cooldown(2, 5.0, key=lambda i: (i.guild_id, i.user.id))
    async def attendance(self, interaction: discord.Interaction) -> None:
        try:
            user, rewards, streak = await self.bot.db.claim_attendance(interaction.user.id)
        except AttendanceAlreadyClaimed:
            await interaction.response.send_message(
                "오늘 출석은 이미 했어요. 내일 다시 만나요!", ephemeral=True
            )
            return
        profile = await self.bot.db.get_profile(interaction.user.id)
        embed = discord.Embed(
            title=f"출석 · {streak}일 연속",
            description=f"보상: {ui.reward_text(rewards)}",
            colour=0xF7A8B8,
        )
        await interaction.response.send_message(
            embeds=[
                embed,
                ui.wallet_embed(
                    user,
                    profile["character"],
                    title="현재 지갑",
                    unlimited=access.has_unlimited_currency(interaction.user),
                ),
            ]
        )

    @app_commands.command(
        name=i18n.command_name("quests", "퀘스트"),
        description=i18n.description("Show today's quests.", "오늘의 퀘스트와 진행도를 봅니다."),
    )
    async def quests(self, interaction: discord.Interaction) -> None:
        quests = await self.bot.db.quests(interaction.user.id)
        await interaction.response.send_message(embed=ui.quests_embed(quests), ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("quest-claim", "퀘스트받기"),
        description=i18n.description("Claim a completed quest reward.", "완료한 퀘스트 보상을 받습니다."),
    )
    @app_commands.describe(quest="보상을 받을 퀘스트")
    @app_commands.choices(quest=QUEST_CHOICES)
    async def quest_claim(self, interaction: discord.Interaction, quest: str) -> None:
        try:
            template, user = await self.bot.db.claim_quest(interaction.user.id, quest)
        except QuestAlreadyClaimed:
            await interaction.response.send_message("이미 보상을 받은 퀘스트예요.", ephemeral=True)
            return
        except QuestNotCompleted as exc:
            await interaction.response.send_message(
                f"아직 완료하지 못했어요. ({exc.args[0]}/{exc.args[1]})", ephemeral=True
            )
            return
        profile = await self.bot.db.get_profile(interaction.user.id)
        embed = discord.Embed(
            title=f"퀘스트 완료 · {template.title}",
            description=f"보상: {ui.reward_text(template.rewards)}",
            colour=0x8AC6D1,
        )
        await interaction.response.send_message(
            embeds=[embed, ui.wallet_embed(user, profile["character"], title="현재 지갑")]
        )


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(EconomyCog(bot))
