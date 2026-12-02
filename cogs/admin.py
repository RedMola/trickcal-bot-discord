"""운영 명령: 잔액 조회·아이템 지급·백업·시즌 마감·서버 설정·감사 로그."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

import access
import i18n
import roles
import ui
from config import settings
from db import UnknownItem

if TYPE_CHECKING:
    from main import TrickcalBot

log = logging.getLogger("trickcal.admin")


class AdminCog(commands.Cog, name="운영"):
    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot

    async def item_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        items = await self.bot.db.list_items(include_disabled=True)
        needle = current.strip().lower()
        return [
            app_commands.Choice(name=f"#{item['id']} {item['name']}", value=str(item["id"]))
            for item in items
            if needle in item["name"].lower()
        ][:25]

    @app_commands.command(
        name=i18n.command_name("balance", "잔액조회"),
        description=i18n.description("[Admin] Check a member balance.", "[관리자] 유저의 잔액을 확인합니다."),
    )
    @app_commands.describe(user="확인할 유저")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def balance(self, interaction: discord.Interaction, user: discord.Member) -> None:
        profile = await self.bot.db.get_profile(user.id)
        await interaction.response.send_message(
            embed=ui.wallet_embed(
                profile["user"],
                profile["character"],
                title=f"{user.display_name} 님의 지갑",
                unlimited=access.has_unlimited_currency(user),
            ),
            ephemeral=True,
        )

    @app_commands.command(
        name=i18n.command_name("grant-item", "아이템지급"),
        description=i18n.description("[Admin] Give items to a member.", "[관리자] 유저에게 아이템을 지급합니다."),
    )
    @app_commands.describe(user="지급 대상", item="아이템", quantity="수량 (1~100)")
    @app_commands.autocomplete(item=item_autocomplete)
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def grant_item(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        item: str,
        quantity: app_commands.Range[int, 1, 100],
    ) -> None:
        try:
            item_id = int(item)
        except ValueError:
            await interaction.response.send_message("목록에서 아이템을 골라 주세요.", ephemeral=True)
            return
        try:
            granted, _ = await self.bot.db.grant_item(
                user.id, item_id, quantity, interaction.user.id
            )
        except UnknownItem:
            await interaction.response.send_message("없는 아이템이에요.", ephemeral=True)
            return
        except ValueError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        await interaction.response.send_message(
            f"{user.mention} 님에게 **{granted['name']}** ×{quantity} 지급 완료.", ephemeral=True
        )

    @app_commands.command(
        name=i18n.command_name("backup", "백업"),
        description=i18n.description("[Admin] Back up the database.", "[관리자] 데이터베이스를 백업합니다."),
    )
    @app_commands.default_permissions(administrator=True)
    async def backup(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        path = await self.bot.db.backup(settings.backup_dir, settings.backup_keep)
        await self.bot.db.record_admin(interaction.user.id, "backup", None, path)
        log.info("backup created: %s", path)
        await interaction.followup.send(f"백업 완료: `{path}`", ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("season-close", "시즌마감"),
        description=i18n.description(
            "[Admin] Close the season and start a new one.",
            "[관리자] 시즌을 마감하고 새 시즌을 시작합니다.",
        ),
    )
    @app_commands.describe(confirm="정말 마감하려면 True")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def season_close(
        self, interaction: discord.Interaction, confirm: bool = False
    ) -> None:
        if not confirm:
            await interaction.response.send_message(
                "시즌을 마감하면 **모든 캐릭터의 레벨이 1로 초기화**됩니다. "
                "진행하려면 `confirm: True`로 다시 실행해 주세요.",
                ephemeral=True,
            )
            return
        await interaction.response.defer()
        result = await self.bot.db.close_season(interaction.user.id)
        season = result["season"]
        lines = [
            f"`{row['rank']}` <@{row['user_id']}> {row['name']} · Lv.{row['level']}"
            for row in result["results"][:5]
        ]
        embed = discord.Embed(
            title=f"시즌 {season['number']} 마감",
            description="\n".join(lines) or "기록이 없어요.",
            colour=0x9B5DE5,
        )
        embed.add_field(name="다음 시즌", value=f"시즌 {result['new_number']}", inline=True)
        embed.add_field(name="초기화", value="캐릭터 레벨 1 · 경험치 0", inline=True)
        await interaction.followup.send(embed=embed)

    @app_commands.command(
        name=i18n.command_name("settings", "설정"),
        description=i18n.description("[Admin] Configure this server.", "[관리자] 서버 설정을 변경합니다."),
    )
    @app_commands.describe(
        announce_channel="레벨업 알림 채널 (비우면 현재 채널)",
        xp_cooldown="경험치 쿨다운(초, 10~3600)",
        levelup_announce="레벨업 알림 켜기/끄기",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def settings_command(
        self,
        interaction: discord.Interaction,
        announce_channel: discord.TextChannel | None = None,
        xp_cooldown: app_commands.Range[int, 10, 3600] | None = None,
        levelup_announce: bool | None = None,
    ) -> None:
        updates: dict[str, object] = {}
        if announce_channel is not None:
            updates["announce_channel_id"] = announce_channel.id
        if xp_cooldown is not None:
            updates["xp_cooldown"] = int(xp_cooldown)
        if levelup_announce is not None:
            updates["levelup_announce"] = 1 if levelup_announce else 0

        if updates:
            current = await self.bot.db.update_guild_settings(interaction.guild_id, **updates)
            await self.bot.db.record_admin(
                interaction.user.id, "settings", interaction.guild_id, str(updates)
            )
        else:
            current = await self.bot.db.get_guild_settings(interaction.guild_id)

        channel_id = current["announce_channel_id"]
        embed = discord.Embed(title="서버 설정", colour=0x8AC6D1)
        embed.add_field(
            name="레벨업 알림 채널",
            value=f"<#{channel_id}>" if channel_id else "현재 채널",
            inline=True,
        )
        embed.add_field(
            name="경험치 쿨다운",
            value=f"{current['xp_cooldown'] or settings.xp_cooldown}초",
            inline=True,
        )
        announce = current["levelup_announce"]
        embed.add_field(
            name="레벨업 알림",
            value=("켜짐" if announce is None and settings.levelup_announce else "꺼짐" if announce is None else "켜짐" if announce else "꺼짐"),
            inline=True,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("role-sync", "역할동기화"),
        description=i18n.description(
            "[Admin] Give star roles to existing members.",
            "[관리자] 활성 캐릭터 성급에 맞춰 멤버들의 역할을 맞춥니다.",
        ),
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def role_sync(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        rows = await self.bot.db.active_characters()
        assigned = 0
        skipped = 0
        failures: list[str] = []
        for row in rows:
            member = interaction.guild.get_member(row["user_id"])
            if member is None:
                skipped += 1
                continue
            note = await roles.sync_star_role(member, row["star"])
            if note is None:
                assigned += 1
            else:
                failures.append(f"{member.mention}: {note}")
        lines = [f"성급 역할 동기화 완료 · **{assigned}명**"]
        if skipped:
            lines.append(f"서버에 없는 유저 {skipped}명은 건너뛰었어요.")
        if failures:
            lines.append("\n".join(failures[:3]))
        await interaction.followup.send("\n".join(lines), ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("audit", "감사로그"),
        description=i18n.description("[Admin] Show recent admin actions.", "[관리자] 최근 운영 기록을 봅니다."),
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def audit(self, interaction: discord.Interaction) -> None:
        rows = await self.bot.db.audit_log(15)
        await interaction.response.send_message(embed=ui.audit_embed(rows), ephemeral=True)


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(AdminCog(bot))
