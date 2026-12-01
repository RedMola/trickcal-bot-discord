"""슬래시 명령의 한국어 이름 번역기.

discord.py 2.7 은 name_localizations 대신 locale_str + Translator 를 쓴다.
명령 이름은 영문 소문자로 두고, extras 에 담아 둔 한국어 이름을 로케일별로 돌려준다.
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


def ko_command_name(name: str, korean: str) -> app_commands.locale_str:
    """명령 이름과 한국어 표기를 묶는다."""
    return app_commands.locale_str(name, ko=korean)
