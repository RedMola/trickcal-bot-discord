"""트릭컬 봇 실행 진입점."""

from __future__ import annotations

import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import commands

import i18n
import onboarding
import roles
from config import settings
from db import Database

log = logging.getLogger("trickcal")

EXTENSIONS = (
    "cogs.economy",
    "cogs.shop",
    "cogs.character",
    "cogs.social",
    "cogs.admin",
    "cogs.leveling",
    "cogs.dungeon",
    "cogs.garden",
    "cogs.banquet",
    "cogs.board",
    "cogs.plaza",
    "cogs.codex",
)


class TrickcalBot(commands.Bot):
    def __init__(self, db: Database) -> None:
        intents = discord.Intents.default()
        # 채팅 경험치 적립(on_message)에 필요하다.
        intents.message_content = True
        # 가입/퇴장 인사에 필요하다.
        intents.members = True
        super().__init__(command_prefix=commands.when_mentioned, intents=intents, help_command=None)
        self.db = db
        self.tree.on_error = self.on_app_command_error

    async def setup_hook(self) -> None:
        await self.db.connect()
        for extension in EXTENSIONS:
            await self.load_extension(extension)
        # 슬래시 명령의 다국어(ko/en) 메타데이터
        await self.tree.set_translator(i18n.KoreanTranslator())
        await self._sync_commands()

    async def _sync_commands(self) -> None:
        if settings.guild_id:
            guild = discord.Object(id=settings.guild_id)
            # 이전 실행에서 남은 길드 명령을 정리한 뒤 현재 전역 명령만 복사한다.
            # (명령 이름 변경/삭제 시 디스코드에 옛 명령이 남아 중복처럼 보이는 것을 방지)
            self.tree.clear_commands(guild=guild)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            log.info("길드 %s 슬래시 명령 %d개 동기화", settings.guild_id, len(synced))
            # 이전에 전역으로 동기화된 명령이 길드 명령과 중복되어 보이는 것을 막기 위해
            # 전역 명령을 정리한다 (단일 길드 개발 모드).
            self.tree.clear_commands(guild=None)
            await self.tree.sync()
            log.info("전역 슬래시 명령 정리 완료")
        else:
            synced = await self.tree.sync()
            log.info("전역 슬래시 명령 %d개 동기화 (반영까지 최대 1시간)", len(synced))

    async def on_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        if isinstance(error, app_commands.MissingPermissions):
            message = "이 명령은 관리자만 사용할 수 있어요."
        elif isinstance(error, app_commands.CommandOnCooldown):
            message = (
                f"조금만 기다려 주세요. **{error.retry_after:.0f}초** 뒤에 다시 시도할 수 있어요."
            )
        elif isinstance(error, app_commands.CheckFailure):
            message = "이 명령을 사용할 권한이 없어요."
        else:
            log.exception("슬래시 명령 처리 실패", exc_info=error)
            message = "명령 처리 중 오류가 발생했어요. 잠시 후 다시 시도해 주세요."

        try:
            if interaction.response.is_done():
                await interaction.followup.send(message, ephemeral=True)
            else:
                await interaction.response.send_message(message, ephemeral=True)
        except discord.HTTPException:
            pass

    async def on_guild_join(self, guild: discord.Guild) -> None:
        log.info("새 서버에 초대됨: %s(%s)", guild.name, guild.id)
        try:
            await roles.setup_guild_roles(guild)
        except Exception:
            log.exception("서버 초기 역할 설정 실패: %s", guild.id)
        channel = guild.system_channel
        me = guild.me
        if channel is None or me is None or not channel.permissions_for(me).send_messages:
            channel = None
            for candidate in guild.text_channels:
                if me is not None and candidate.permissions_for(me).send_messages:
                    channel = candidate
                    break
        if channel is not None:
            try:
                await channel.send(
                    "트릭컬 봇이 서버에 찾아왔어요! `/서버설정`으로 역할과 기본 설정을 준비해 주세요.\n"
                    "`/사도설정`으로 역할군과 성격을 고를 수 있어요."
                )
            except discord.HTTPException:
                pass

    async def _greeting_channel(self, guild: discord.Guild, channel_id: int | None) -> discord.TextChannel | None:
        if channel_id:
            channel = guild.get_channel(channel_id)
            if isinstance(channel, discord.TextChannel):
                return channel
        channel = guild.system_channel
        if channel is not None and channel.permissions_for(guild.me).send_messages:
            return channel
        for candidate in guild.text_channels:
            if candidate.permissions_for(guild.me).send_messages:
                return candidate
        return None

    def _render_greeting(self, template: str | None, default: str, member: discord.Member) -> str:
        text = template or default
        text = text.replace("{member}", member.mention)
        text = text.replace("{user}", member.mention)
        text = text.replace("{name}", member.display_name)
        text = text.replace("{guild}", member.guild.name)
        text = text.replace("{server}", member.guild.name)
        return text

    async def on_member_join(self, member: discord.Member) -> None:
        if member.bot:
            return
        try:
            settings = await self.db.get_guild_settings(member.guild.id)
        except Exception:
            log.exception("환영 인사 설정 조회 실패: %s", member.guild.id)
            return
        channel = await self._greeting_channel(
            member.guild, settings.get("welcome_channel_id")
        )
        if channel is None:
            return
        default = "{member}님, {guild}에 오신 것을 환영해요! 🎉"
        text = self._render_greeting(settings.get("welcome_message"), default, member)
        try:
            await channel.send(text)
        except discord.HTTPException:
            log.exception("환영 인사 전송 실패: %s", member.guild.id)

        if settings.get("onboarding_enabled", 1):
            try:
                await onboarding.send_onboarding(self, member, channel)
            except Exception:
                log.exception("사도 설정 안내 전송 실패: %s", member.guild.id)

    async def on_member_remove(self, member: discord.Member) -> None:
        if member.bot:
            return
        try:
            settings = await self.db.get_guild_settings(member.guild.id)
        except Exception:
            log.exception("퇴장 인사 설정 조회 실패: %s", member.guild.id)
            return
        channel = await self._greeting_channel(
            member.guild, settings.get("leave_channel_id")
        )
        if channel is None:
            return
        default = "{member}님이 {guild}을 떠났어요. 👋"
        text = self._render_greeting(settings.get("leave_message"), default, member)
        try:
            await channel.send(text)
        except discord.HTTPException:
            log.exception("퇴장 인사 전송 실패: %s", member.guild.id)

    async def on_ready(self) -> None:
        log.info("%s(%s) 로그인 완료", self.user, getattr(self.user, "id", "?"))

    async def close(self) -> None:
        await self.db.close()
        await super().close()


async def main() -> None:
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not settings.token:
        raise SystemExit(
            "DISCORD_TOKEN 이 없습니다. .env.example 을 복사해 .env 를 만들고 토큰을 채워 주세요."
        )

    bot = TrickcalBot(Database(settings.database_path))
    try:
        async with bot:
            await bot.start(settings.token)
    except discord.PrivilegedIntentsRequired:
        raise SystemExit(
            "MESSAGE CONTENT INTENT 가 꺼져 있어 봇을 시작할 수 없습니다.\n"
            "Discord Developer Portal → 해당 애플리케이션 → Bot → Privileged Gateway Intents 에서\n"
            "MESSAGE CONTENT INTENT 를 켠 뒤 다시 실행해 주세요."
        ) from None
    except discord.LoginFailure:
        raise SystemExit(
            "DISCORD_TOKEN 이 올바르지 않습니다. Developer Portal 에서 새 토큰을 발급해 .env 를 갱신해 주세요."
        ) from None


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
