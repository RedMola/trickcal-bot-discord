"""디스코드 역할 동기화 — 성급(1~5성) 역할과 역할군 역할."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Final

import discord

import economy

STAR_ROLE_NAMES: Final[dict[int, str]] = {
    1: "1성",
    2: "2성",
    3: "3성",
    4: "4성",
    5: "5성",
}

# 역할을 새로 만들 때만 쓰는 색 (이미 있는 역할은 그대로 둔다)
STAR_ROLE_COLOURS: Final[dict[int, int]] = {
    1: 0x9E9E9E,
    2: 0x4CAF50,
    3: 0x2196F3,
    4: 0x9C27B0,
    5: 0xFFC107,
}

# 역할군 역할 색
CLASS_ROLE_COLOURS: Final[dict[str, int]] = {
    "탱커": 0x5C8D89,
    "딜러": 0xE4572E,
    "서포터": 0x8D6CC7,
}

# 성격 역할 색
PERSONALITY_ROLE_COLOURS: Final[dict[str, int]] = {
    "밝음": 0xFFD54F,
    "츤데레": 0xF06292,
    "쿨": 0x64B5F6,
    "다정": 0x81C784,
    "엉뚱": 0xBA68C8,
}

ROLE_NAMES: Final[frozenset[str]] = frozenset(STAR_ROLE_NAMES.values())
CLASS_ROLE_NAMES: Final[frozenset[str]] = frozenset(economy.CHARACTER_CLASSES)
PERSONALITY_ROLE_NAMES: Final[dict[str, str]] = {
    personality: personality for personality in economy.CHARACTER_PERSONALITIES
}
PERSONALITY_ROLES: Final[frozenset[str]] = frozenset(economy.CHARACTER_PERSONALITIES)
REASON: Final[str] = "트릭컬 역할 갱신"

# 대량 동기화가 디스코드 요청 제한에 걸리지 않도록 하는 상한
SYNC_BATCH_LIMIT: Final[int] = 100
SYNC_DELAY_SECONDS: Final[float] = 0.3
SYNC_BUDGET_SECONDS: Final[float] = 30.0


def star_role_name(star: int) -> str:
    """성급(1~5)에 해당하는 역할 이름."""
    try:
        return STAR_ROLE_NAMES[star]
    except KeyError:
        raise ValueError(f"unknown star: {star}") from None


def stale_star_roles(role_names: Iterable[str], star: int) -> list[str]:
    """회수해야 할(=대상 성급이 아닌) 성급 역할 이름들."""
    target = star_role_name(star)
    return [name for name in role_names if name in ROLE_NAMES and name != target]


def needs_sync(role_names: Iterable[str], star: int) -> bool:
    """대상 성급 역할이 없거나 다른 성급 역할을 들고 있으면 True."""
    held = set(role_names)
    target = star_role_name(star)
    return target not in held or any(name in ROLE_NAMES and name != target for name in held)


async def _sync_role(
    member: discord.abc.User, target: str, colour: int, known: frozenset[str]
) -> str | None:
    """target 역할을 지급하고 같은 종류(known)의 다른 역할은 회수한다.

    성공하면 None, 사용자에게 보여줄 안내가 필요하면 문장을 돌려준다.
    (DM·권한 부족 같은 경우에도 호출한 명령은 실패시키지 않는다)
    """
    if not isinstance(member, discord.Member):
        return None

    guild = member.guild
    me = guild.me
    if me is None or not me.guild_permissions.manage_roles:
        return "봇에 **역할 관리** 권한이 없어 역할을 지급하지 못했어요."

    role = discord.utils.get(guild.roles, name=target)
    if role is None:
        try:
            role = await guild.create_role(
                name=target,
                colour=discord.Colour(colour),
                reason=REASON,
            )
        except discord.Forbidden:
            return f"`{target}` 역할을 만들 권한이 없어요."
        except discord.HTTPException:
            return f"`{target}` 역할 생성 중 디스코드 오류가 발생했어요."

    stale = [held for held in member.roles if held.name in known and held != role]
    try:
        if stale:
            await member.remove_roles(*stale, reason=REASON)
        if role not in member.roles:
            await member.add_roles(role, reason=REASON)
    except discord.Forbidden:
        return (
            "역할 순서 때문에 역할을 바꾸지 못했어요. "
            "서버 설정에서 봇 역할을 해당 역할보다 위로 올려 주세요."
        )
    except discord.HTTPException:
        return "역할 갱신 중 디스코드 오류가 발생했어요."
    return None


async def sync_star_role(member: discord.abc.User, star: int) -> str | None:
    """멤버에게 성급 역할을 주고 이전 성급 역할을 회수한다."""
    return await _sync_role(member, star_role_name(star), STAR_ROLE_COLOURS[star], ROLE_NAMES)


async def sync_class_role(member: discord.abc.User, role_class: str) -> str | None:
    """멤버에게 역할군 역할을 주고 다른 역할군 역할을 회수한다."""
    if role_class not in CLASS_ROLE_COLOURS:
        return None
    return await _sync_role(member, role_class, CLASS_ROLE_COLOURS[role_class], CLASS_ROLE_NAMES)


def personality_role_name(personality: str) -> str:
    """성격에 해당하는 역할 이름."""
    if personality not in PERSONALITY_ROLE_COLOURS:
        raise ValueError(f"unknown personality: {personality}")
    return PERSONALITY_ROLE_NAMES[personality]


async def sync_personality_role(member: discord.abc.User, personality: str) -> str | None:
    """멤버에게 성격 역할을 주고 다른 성격 역할을 회수한다."""
    if personality not in PERSONALITY_ROLE_COLOURS:
        return None
    return await _sync_role(
        member, personality, PERSONALITY_ROLE_COLOURS[personality], PERSONALITY_ROLES
    )


async def sync_character_roles(
    member: discord.abc.User, character: dict[str, Any]
) -> list[str]:
    """성급·역할군 역할을 한 번에 맞추고, 사용자에게 보여줄 안내만 돌려준다."""
    notes = [
        await sync_star_role(member, character["star"]),
        await sync_class_role(member, character.get("role_class", economy.DEFAULT_CLASS)),
        await sync_personality_role(
            member, character.get("personality", economy.DEFAULT_PERSONALITY)
        ),
    ]
    return [note for note in notes if note]


async def _ensure_guild_role(
    guild: discord.Guild, name: str, colour: int
) -> discord.Role | None:
    """길드에 역할이 없으면 만들어 둔다. 이미 있으면 그대로 둔다."""
    roles_list = getattr(guild, "roles", None)
    if roles_list is None:
        roles_list = []
    existing = discord.utils.get(roles_list, name=name)
    if existing is not None:
        return existing
    me = getattr(guild, "me", None)
    permissions = getattr(me, "guild_permissions", None) if me is not None else None
    if me is not None and permissions is not None and not getattr(permissions, "manage_roles", False):
        return None
    try:
        return await guild.create_role(name=name, colour=discord.Colour(colour), reason=REASON)
    except (discord.Forbidden, discord.HTTPException):
        return None


async def setup_guild_roles(guild: discord.Guild) -> list[str]:
    """서버 초기 설정: 성급·역할군·성격 역할을 미리 만들어 둔다."""
    notes: list[str] = []
    created = 0
    for star, colour in STAR_ROLE_COLOURS.items():
        role = await _ensure_guild_role(guild, star_role_name(star), colour)
        if role is None and discord.utils.get(getattr(guild, "roles", []) or [], name=star_role_name(star)) is None:
            notes.append(f"`{star_role_name(star)}` 역할을 만들지 못했어요.")
        else:
            created += 1
    for role_class, colour in CLASS_ROLE_COLOURS.items():
        role = await _ensure_guild_role(guild, role_class, colour)
        if role is None and discord.utils.get(getattr(guild, "roles", []) or [], name=role_class) is None:
            notes.append(f"`{role_class}` 역할을 만들지 못했어요.")
        else:
            created += 1
    for personality, colour in PERSONALITY_ROLE_COLOURS.items():
        role = await _ensure_guild_role(guild, personality, colour)
        if role is None and discord.utils.get(getattr(guild, "roles", []) or [], name=personality) is None:
            notes.append(f"`{personality}` 역할을 만들지 못했어요.")
        else:
            created += 1
    if not notes:
        notes.append(f"역할 {created}개를 준비했어요.")
    return notes


# 호환용 별칭
setup_guild = setup_guild_roles
setup_server = setup_guild_roles
setup_server_roles = setup_guild_roles
ensure_guild_roles = setup_guild_roles
initialize_guild = setup_guild_roles
server_setup = setup_guild_roles
