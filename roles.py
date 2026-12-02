"""성급(1성~5성)에 대응하는 디스코드 역할을 맞춰 준다."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final

import discord

STAR_ROLE_NAMES: Final[dict[int, str]] = {
    1: "1성",
    2: "2성",
    3: "3성",
    4: "4성",
    5: "5성",
}

# 역할을 새로 만들 때 쓰는 색 (이미 있으면 그대로 둔다)
STAR_ROLE_COLOURS: Final[dict[int, int]] = {
    1: 0x9E9E9E,
    2: 0x4CAF50,
    3: 0x2196F3,
    4: 0x9C27B0,
    5: 0xFFC107,
}

REASON: Final[str] = "트릭컬 성급 역할 갱신"


def star_role_name(star: int) -> str:
    """성급(1~5)에 해당하는 역할 이름."""
    if star not in STAR_ROLE_NAMES:
        raise ValueError(f"unknown star: {star}")
    return STAR_ROLE_NAMES[star]


def plan_star_roles(current_names: Iterable[str], star: int) -> tuple[list[str], str]:
    """지워야 할 성급 역할 이름들과 새로 줄 역할 이름을 계산한다."""
    target = star_role_name(star)
    held = set(current_names)
    remove = [
        name for name in STAR_ROLE_NAMES.values() if name in held and name != target
    ]
    return remove, target


async def sync_star_role(member: discord.abc.User, star: int) -> str | None:
    """멤버에게 성급 역할을 부여하고 이전 성급 역할을 회수한다.

    성공하면 None, 사용자에게 보여줄 안내가 필요하면 문장을 돌려준다.
    (DM 이나 봇 권한 부족 같은 경우에도 명령 자체는 실패시키지 않는다)
    """
    if not isinstance(member, discord.Member):
        return None

    guild = member.guild
    target_name = star_role_name(star)
    me = guild.me
    if me is None or not me.guild_permissions.manage_roles:
        return "봇에 **역할 관리** 권한이 없어 성급 역할을 지급하지 못했어요."

    by_name = {role.name: role for role in guild.roles}
    role = by_name.get(target_name)
    if role is None:
        try:
            role = await guild.create_role(
                name=target_name,
                colour=discord.Colour(STAR_ROLE_COLOURS[star]),
                mentionable=False,
                hoist=False,
                reason=REASON,
            )
        except discord.Forbidden:
            return f"`{target_name}` 역할을 만들 권한이 없어요."
        except discord.HTTPException:
            return f"`{target_name}` 역할 생성 중 디스코드 오류가 발생했어요."
        by_name[target_name] = role

    remove_names, _ = plan_star_roles([held.name for held in member.roles], star)
    removable = [by_name[name] for name in remove_names if name in by_name]

    try:
        if removable:
            await member.remove_roles(*removable, reason=REASON)
        if role not in member.roles:
            await member.add_roles(role, reason=REASON)
    except discord.Forbidden:
        return (
            "역할 순서 때문에 성급 역할을 바꾸지 못했어요. "
            "서버 설정에서 봇 역할을 성급 역할보다 위로 올려 주세요."
        )
    except discord.HTTPException:
        return "성급 역할 갱신 중 디스코드 오류가 발생했어요."
    return None
