"""트릭컬 봇 실행 진입점."""

from __future__ import annotations

import asyncio
import logging

import discord
from discord.ext import commands

import i18n
from config import settings
from db import Database

log = logging.getLogger("trickcal")

EXTENSIONS = ("cogs.economy", "cogs.shop", "cogs.leveling")


class TrickcalBot(commands.Bot):
    def __init__(self, db: Database) -> None:
        intents = discord.Intents.default()
        # 채팅 경험치 적립(on_message)에 필요하다.
        intents.message_content = True
        super().__init__(command_prefix=commands.when_mentioned, intents=intents, help_command=None)
        self.db = db

    async def setup_hook(self) -> None:
        await self.db.connect()
        for extension in EXTENSIONS:
            await self.load_extension(extension)
        # 슬래시 명령의 한국어 이름 번역
        await self.tree.set_translator(i18n.KoreanTranslator())
        await self._sync_commands()

    async def _sync_commands(self) -> None:
        if settings.guild_id:
            guild = discord.Object(id=settings.guild_id)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            log.info("길드 %s 에 슬래시 명령 %d개 동기화", settings.guild_id, len(synced))
        else:
            synced = await self.tree.sync()
            log.info("전역 슬래시 명령 %d개 동기화 (반영까지 최대 1시간)", len(synced))

    async def on_ready(self) -> None:
        log.info("%s(%s) 로그인 완료", self.user, getattr(self.user, "id", "?"))

    async def close(self) -> None:
        await self.db.close()
        await super().close()


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not settings.token:
        raise SystemExit(
            "DISCORD_TOKEN 이 없습니다. .env.example 을 복사해 .env 를 만들고 토큰을 채워 주세요."
        )

    bot = TrickcalBot(Database(settings.database_path))
    async with bot:
        await bot.start(settings.token)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
