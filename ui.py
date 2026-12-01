"""디스코드 임베드 렌더링."""

from __future__ import annotations

from typing import Any

import discord

import economy


def format_number(value: int) -> str:
    return f"{value:,}"


def wallet_embed(
    user: dict[str, Any], title: str = "지갑", unlimited: bool = False
) -> discord.Embed:
    embed = discord.Embed(title=title, colour=0xF7A8B8)
    if unlimited:
        embed.description = "\n".join(
            f"{economy.CURRENCY_NAMES[currency]} **∞**"
            for currency in economy.CURRENCIES
        )
    else:
        embed.description = "\n".join(
            f"{economy.CURRENCY_NAMES[currency]} **{format_number(user[currency])}**"
            for currency in economy.CURRENCIES
        )

    cap = economy.max_level_for_star(user["star"])
    cap_text = "무제한" if cap is None else f"Lv.{cap}"
    need = economy.xp_to_next_level(user["level"])
    level_line = (
        f"**Lv.{user['level']}** / 상한 {cap_text}\n"
        f"경험치 `{format_number(user['xp'])} / {format_number(need)}`"
    )
    if economy.is_level_capped(user["level"], user["star"]):
        level_line += "\n-# 상한 도달 · `/돌파`로 성급을 올릴 수 있어요"
    embed.add_field(name="성장", value=level_line, inline=True)

    stars = "★" * user["star"] + "☆" * (economy.MAX_STAR - user["star"])
    aside_line = f"{stars}\n어사이드 **Lv.{user['aside_level']}** / {economy.MAX_ASIDE_LEVEL}"
    embed.add_field(name="성급 · 어사이드", value=aside_line, inline=True)

    embed.set_footer(text="서버 매니저 · 재화 무한" if unlimited else "트릭컬 봇")
    return embed


def cost_text(costs: dict[str, int]) -> str:
    return " + ".join(
        f"{economy.CURRENCY_NAMES[currency]} {format_number(amount)}"
        for currency, amount in costs.items()
    )


def shop_embed(items: list[dict[str, Any]]) -> discord.Embed:
    embed = discord.Embed(
        title="상점",
        colour=0x8AC6D1,
        description="`/구매`로 아이템을 살 수 있어요.",
    )
    for item in items:
        price = f"{economy.CURRENCY_NAMES[item['price_currency']]} {format_number(item['price_amount'])}"
        if item["reward_kind"] == "xp":
            reward = f"경험치 {format_number(item['reward_amount'])}"
        else:
            reward = (
                f"{economy.CURRENCY_NAMES[item['reward_currency']]} "
                f"{format_number(item['reward_amount'])}"
            )
        embed.add_field(
            name=f"#{item['id']} {item['name']}",
            value=f"{item['description']}\n가격 **{price}** · 지급 {reward}",
            inline=False,
        )
    if not items:
        embed.description = "지금은 판매 중인 아이템이 없어요."
    return embed
