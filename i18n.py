"""슬래시 명령의 다국어 메타데이터.

discord.py 2.7 은 name_localizations 대신 locale_str + Translator 를 쓴다.
명령 이름은 영문 소문자로 두고, extras 에 담아 둔 로케일별 문구를 돌려준다.
"""

from __future__ import annotations

from discord import Locale, app_commands


class KoreanTranslator(app_commands.Translator):
    async def translate(
        self,
        string: app_commands.locale_str,
        locale: Locale,
        context: "app_commands.TranslationContextTypes",
    ) -> str | None:
        extras = getattr(string, "extras", None) or {}
        translated = extras.get(locale.value)
        return translated if isinstance(translated, str) else None


def command_name(name: str, korean: str) -> app_commands.locale_str:
    """영문 명령 이름 + 한국어 표기."""
    return app_commands.locale_str(name, ko=korean)


def description(english: str, korean: str) -> app_commands.locale_str:
    """영문 설명 + 한국어 설명 (클라이언트 로케일에 맞게 표시)."""
    return app_commands.locale_str(english, ko=korean)
