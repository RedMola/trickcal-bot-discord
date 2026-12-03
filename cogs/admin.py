"""운영 명령: 잔액 조회·아이템 지급·백업·시즌 마감·서버 설정·감사 로그."""

from __future__ import annotations

import asyncio
import logging
import time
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
        self._role_sync_running: set[int] = set()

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
                "시즌을 마감하면 **모든 사도의 레벨이 1로 초기화**됩니다. "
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
        embed.add_field(name="초기화", value="사도 레벨 1 · 경험치 0", inline=True)
        await interaction.followup.send(embed=embed)

    @app_commands.command(
        name=i18n.command_name("settings", "설정"),
        description=i18n.description("[Admin] Configure this server.", "[관리자] 서버 설정을 변경합니다."),
    )
    @app_commands.describe(
        announce_channel="레벨업 알림 채널 (비우면 현재 채널)",
        xp_cooldown="경험치 쿨다운(초, 10~3600)",
        levelup_announce="레벨업 알림 켜기/끄기",
        onboarding="가입 시 역할군·성격 선택 안내 보내기",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def settings_command(
        self,
        interaction: discord.Interaction,
        announce_channel: discord.TextChannel | None = None,
        xp_cooldown: app_commands.Range[int, 10, 3600] | None = None,
        levelup_announce: bool | None = None,
        onboarding: bool | None = None,
    ) -> None:
        updates: dict[str, object] = {}
        if announce_channel is not None:
            updates["announce_channel_id"] = announce_channel.id
        if xp_cooldown is not None:
            updates["xp_cooldown"] = int(xp_cooldown)
        if levelup_announce is not None:
            updates["levelup_announce"] = 1 if levelup_announce else 0
        if onboarding is not None:
            updates["onboarding_enabled"] = 1 if onboarding else 0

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
        embed.add_field(
            name="가입 사도 설정",
            value="켜짐" if current.get("onboarding_enabled", 1) else "꺼짐",
            inline=True,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("role-sync", "역할동기화"),
        description=i18n.description(
            "[Admin] Give star roles to existing members.",
            "[관리자] 내 사도 성급에 맞춰 멤버들의 역할을 맞춥니다.",
        ),
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def role_sync(self, interaction: discord.Interaction) -> None:
        guild_id = interaction.guild_id
        if guild_id in self._role_sync_running:
            await interaction.response.send_message(
                "이미 역할 동기화가 진행 중이에요. 끝난 뒤 다시 실행해 주세요.", ephemeral=True
            )
            return

        self._role_sync_running.add(guild_id)
        await interaction.response.defer(ephemeral=True)
        try:
            rows = await self.bot.db.active_characters()
            targets: list[tuple[discord.Member, int]] = []
            missing = 0
            for row in rows:
                member = interaction.guild.get_member(row["user_id"])
                if member is None or member.bot:
                    missing += 1
                    continue
                targets.append((member, row["star"]))

            started = time.monotonic()
            done = 0
            already = 0
            failures: list[str] = []
            for member, star in targets:
                # 이미 맞는 멤버는 요청도 시간도 쓰지 않는다.
                if not roles.needs_sync([held.name for held in member.roles], star):
                    already += 1
                    continue
                # 요청 제한 보호: 한 번에 처리할 인원과 시간을 제한한다.
                if done >= roles.SYNC_BATCH_LIMIT:
                    break
                if time.monotonic() - started > roles.SYNC_BUDGET_SECONDS:
                    break
                note = await roles.sync_star_role(member, star, db=self.bot.db)
                done += 1
                if note:
                    failures.append(f"{member.mention}: {note}")
                await asyncio.sleep(roles.SYNC_DELAY_SECONDS)

            remaining = len(targets) - done - already
            lines = [f"성급 역할 동기화 · **{done}명** 변경"]
            if already:
                lines.append(f"이미 맞는 멤버 {already}명은 건너뛰었어요.")
            if missing:
                lines.append(f"서버에 없는 유저 {missing}명은 건너뛰었어요.")
            if remaining > 0:
                lines.append(
                    f"요청 제한 보호를 위해 **{remaining}명**은 남겨 뒀어요. "
                    "`/역할동기화`를 한 번 더 실행해 주세요."
                )
            if failures:
                lines.append("실패 예시: " + " / ".join(failures[:3]))
            await interaction.followup.send("\n".join(lines), ephemeral=True)
        finally:
            self._role_sync_running.discard(guild_id)

    @app_commands.command(
        name=i18n.command_name("server-setup", "서버설정"),
        description=i18n.description(
            "[Admin] Prepare star/class/personality roles for this server.",
            "[관리자] 이 서버에 성급·역할군·성격 역할을 준비합니다.",
        ),
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def server_setup(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        notes = await roles.setup_guild_roles(interaction.guild)
        await self.bot.db.record_admin(
            interaction.user.id, "server_setup", interaction.guild_id, ", ".join(notes)
        )
        await interaction.followup.send("\n".join(notes), ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("role-map", "역할매핑"),
        description=i18n.description(
            "[Admin] Map a personality/star/class to an existing Discord role.",
            "[관리자] 성격·성급·역할군을 기존 디스코드 역할에 직접 대응시킵니다.",
        ),
    )
    @app_commands.describe(
        kind="대응 종류 (성격/성급/역할군)",
        key="대응 키 (예: 우울, 3성, 탱커)",
        role="대응할 디스코드 역할",
    )
    @app_commands.choices(
        kind=[
            app_commands.Choice(name="성격", value="personality"),
            app_commands.Choice(name="성급", value="star"),
            app_commands.Choice(name="역할군", value="class"),
        ]
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def role_map(
        self,
        interaction: discord.Interaction,
        kind: str,
        key: str,
        role: discord.Role,
    ) -> None:
        await self.bot.db.set_guild_role_mapping(
            interaction.guild_id, kind, key, role.id
        )
        await self.bot.db.record_admin(
            interaction.user.id, "role_map", interaction.guild_id,
            f"{kind}:{key} -> {role.id}",
        )
        await interaction.response.send_message(
            f"`{key}` ({kind}) → {role.mention} 역할로 대응했어요.",
            ephemeral=True,
        )

    @app_commands.command(
        name=i18n.command_name("audit", "감사로그"),
        description=i18n.description("[Admin] Show recent admin actions.", "[관리자] 최근 운영 기록을 봅니다."),
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def audit(self, interaction: discord.Interaction) -> None:
        rows = await self.bot.db.audit_log(15)
        await interaction.response.send_message(embed=ui.audit_embed(rows), ephemeral=True)


    @app_commands.command(
        name=i18n.command_name("welcome", "환영설정"),
        description=i18n.description(
            "[Admin] Configure welcome/leave greeting channels and messages.",
            "[관리자] 가입/퇴장 인사 채널과 메시지를 설정합니다.",
        ),
    )
    @app_commands.describe(
        welcome_channel="가입 인사 채널 (비우면 현재 채널)",
        leave_channel="퇴장 인사 채널 (비우면 현재 채널)",
        welcome_message="가입 인사 메시지 ({member}, {guild} 사용 가능)",
        leave_message="퇴장 인사 메시지 ({member}, {guild} 사용 가능)",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def welcome(
        self,
        interaction: discord.Interaction,
        welcome_channel: discord.TextChannel | None = None,
        leave_channel: discord.TextChannel | None = None,
        welcome_message: str | None = None,
        leave_message: str | None = None,
    ) -> None:
        updates: dict[str, object] = {}
        if welcome_channel is not None:
            updates["welcome_channel_id"] = welcome_channel.id
        if leave_channel is not None:
            updates["leave_channel_id"] = leave_channel.id
        if welcome_message is not None:
            updates["welcome_message"] = welcome_message
        if leave_message is not None:
            updates["leave_message"] = leave_message

        if updates:
            current = await self.bot.db.update_guild_settings(
                interaction.guild_id, **updates
            )
            await self.bot.db.record_admin(
                interaction.user.id, "welcome", interaction.guild_id, str(updates)
            )
        else:
            current = await self.bot.db.get_guild_settings(interaction.guild_id)

        embed = discord.Embed(title="환영/퇴장 인사 설정", colour=0x8AC6D1)
        wc = current.get("welcome_channel_id")
        lc = current.get("leave_channel_id")
        embed.add_field(
            name="가입 인사 채널",
            value=f"<#{wc}>" if wc else "미설정 (system 채널)",
            inline=True,
        )
        embed.add_field(
            name="퇴장 인사 채널",
            value=f"<#{lc}>" if lc else "미설정 (system 채널)",
            inline=True,
        )
        embed.add_field(
            name="가입 인사 메시지",
            value=current.get("welcome_message") or "기본 메시지",
            inline=False,
        )
        embed.add_field(
            name="퇴장 인사 메시지",
            value=current.get("leave_message") or "기본 메시지",
            inline=False,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(AdminCog(bot))
