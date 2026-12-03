"""디스코드 임베드 렌더링."""

from __future__ import annotations

import time
from typing import Any

import discord

import economy
import gear

KIND_LABELS = {
    "grant": "지급",
    "revoke": "회수",
    "transfer_in": "송금 받음",
    "transfer_out": "송금 보냄",
    "purchase": "구매",
    "breakthrough": "돌파",
    "aside": "어사이드",
    "quest": "퀘스트",
    "attendance": "출석",
    "item_use": "아이템 사용",
    "admin_item": "운영 지급",
    "season": "시즌 보상",
    "character_create": "사도 설정",
    "garden_plant": "정원 심기",
    "garden_harvest": "정원 수확",
    "level_up": "레벨업 보상",
    "cook": "요리",
    "affinity": "호감도 상승",
    "board_paint": "보드 칠하기",
    "board_gate": "관문 개방",
    "gear_enhance": "장비 강화",
    "gear_rank_up": "장비 랭크업",
    "plaza": "모여라 사도",
    "plaza_shine": "빛나라 사도",
}


def format_number(value: int) -> str:
    return f"{value:,}"


def cost_text(costs: dict[str, int]) -> str:
    return " + ".join(
        f"{economy.CURRENCY_NAMES[currency]} {format_number(amount)}"
        for currency, amount in costs.items()
    )


def reward_text(rewards: dict[str, int]) -> str:
    return ", ".join(
        f"{economy.CURRENCY_NAMES[currency]} {format_number(amount)}"
        for currency, amount in rewards.items()
    )


def star_text(star: int) -> str:
    return "★" * star + "☆" * (economy.MAX_STAR - star)


def level_text(character: dict[str, Any]) -> str:
    cap = economy.max_level_for_star(character["star"])
    cap_text = "무제한" if cap is None else f"Lv.{cap}"
    need = economy.xp_to_next_level(character["level"])
    text = (
        f"**Lv.{character['level']}** / 상한 {cap_text}\n"
        f"경험치 `{format_number(character['xp'])} / {format_number(need)}`"
    )
    if economy.is_level_capped(character["level"], character["star"]):
        text += "\n-# 상한 도달 · `/돌파`로 성급을 올릴 수 있어요"
    return text


def aside_text(character: dict[str, Any]) -> str:
    """어사이드 이름과 성급에 따른 해금 상태."""
    name = (character.get("aside_name") or "").strip()
    label = f"**{name}** · " if name else ""
    if character["star"] < economy.ASIDE_UNLOCK_STAR:
        return f"어사이드 {label}미해금 · {economy.ASIDE_UNLOCK_STAR}성에서 열려요"
    return f"어사이드 {label}**Lv.{character['aside_level']}** / {economy.MAX_ASIDE_LEVEL}"


def traits_text(character: dict[str, Any]) -> str:
    """역할군과 성격."""
    role_class = character.get("role_class") or economy.DEFAULT_CLASS
    personality = character.get("personality") or economy.DEFAULT_PERSONALITY
    return f"역할군 **{role_class}** · 성격 **{personality}**"


def skill_text(character: dict[str, Any]) -> str:
    """스킬 레벨·상한·경험치 보너스."""
    level = character.get("skill_level", 1)
    cap = economy.skill_level_cap(character.get("aside_level", 1))
    text = (
        f"스킬 **Lv.{level}** / {economy.MAX_SKILL_LEVEL}"
        f" · 경험치 +{economy.skill_bonus_pct(level)}%"
    )
    if level >= cap and cap < economy.MAX_SKILL_LEVEL:
        text += (
            f"\n-# 어사이드 Lv.{economy.skill_required_aside(cap + 1)}에서 "
            f"Lv.{cap + 1} 열림"
        )
    return text


def gear_text(character: dict[str, Any]) -> str:
    """장비 랭크·6부위 강화·장비 전투력."""
    rank = max(1, min(int(character.get("gear_rank", 1)), economy.MAX_GEAR_RANK))
    enhance_total = int(character.get("gear_enhance_total", 0) or 0)
    power = int(character.get("gear_power", 0) or 0)
    return (
        f"장비 **RANK {rank}** / {economy.MAX_GEAR_RANK}"
        f" · 6부위 강화 +{enhance_total}"
        f" · 전투력 +{format_number(power)}"
    )


def gear_embed(state: dict[str, Any]) -> discord.Embed:
    """내 사도의 장비 6부위 상태."""
    embed = discord.Embed(
        title=f"장비 · {state['character']['name']}",
        description=(
            f"RANK **{state['rank']}** / {state['max_rank']} · 6부위"
            f" · 장비 전투력 **{format_number(state['power'])}**"
        ),
        colour=0x8AC6D1,
    )
    for slot in state["slots"]:
        lines = [
            f"강화 **+{slot['enhance']}** / {state['max_enhance']}",
            f"전투력 {format_number(slot['power'])}",
        ]
        if slot["next_cost"]:
            lines.append(f"다음 강화: {cost_text(slot['next_cost'])}")
        else:
            lines.append("최대 강화")
        embed.add_field(name=slot["name"], value="\n".join(lines), inline=True)
    if state["next_rank_cost"]:
        lines = [cost_text(state["next_rank_cost"])]
        required = int(state.get("next_rank_level", 0) or 0)
        if required:
            level = int(state.get("level", 1))
            mark = "충족" if level >= required else f"부족 · 현재 Lv.{level}"
            lines.append(f"필요 사도 Lv.{required} ({mark})")
        lines.append("6부위 강화가 초기화되고 제련석 절반을 돌려받아요.")
        embed.add_field(
            name=f"랭크업 {state['rank']} → {state['rank'] + 1}",
            value="\n".join(lines),
            inline=False,
        )
    embed.set_footer(text="장비 능력치는 랭크별 사도 104명 같은 부위 평균입니다")
    return embed


def wallet_embed(
    user: dict[str, Any],
    character: dict[str, Any],
    title: str = "지갑",
    unlimited: bool = False,
) -> discord.Embed:
    embed = discord.Embed(title=title, colour=0xF7A8B8)
    embed.description = "\n".join(
        f"{economy.CURRENCY_NAMES[currency]} "
        f"**{'∞' if unlimited else format_number(user[currency])}**"
        for currency in economy.CURRENCIES
    )
    embed.add_field(name="성장", value=level_text(character), inline=True)
    embed.add_field(
        name=f"사도 · {character['name']}",
        value=(
            f"{star_text(character['star'])}\n{aside_text(character)}\n"
            f"{traits_text(character)}\n{skill_text(character)}\n{gear_text(character)}"
        ),
        inline=True,
    )
    embed.set_footer(text="서버 매니저 · 재화 무한" if unlimited else "트릭컬 봇")
    return embed


def profile_embed(
    profile: dict[str, Any], title: str = "프로필", unlimited: bool = False
) -> discord.Embed:
    user = profile["user"]
    character = profile["character"]
    embed = wallet_embed(user, character, title=title, unlimited=unlimited)
    power = profile.get("power", 0)
    rank = profile.get("combat_rank") or {}
    rank_text = (
        f"서버 **{rank['rank']}위** / {rank['total']}명"
        if rank.get("rank")
        else "아직 순위에 없음"
    )
    board_power = profile.get("board_power", 0)
    embed.add_field(
        name="종합 전투력",
        value=(
            f"**{format_number(power)}** · {rank_text}\n"
            f"보드 {format_number(board_power)}"
            f" · 레벨 {format_number(profile.get('level_power', 0))}"
            f" · 스킬 {format_number(profile.get('skill_power', 0))}"
            f" · 장비 {format_number(profile.get('gear_power', 0))}"
            f" · 광장 {format_number(profile.get('plaza_power', 0))}\n"
            f"던전·정원 보상 +{economy.board_bonus_pct(board_power)}%"
        ),
        inline=False,
    )
    return embed


def plaza_embed(state: dict[str, Any]) -> discord.Embed:
    """모여라 사도 — 빛으로 올리는 광장 스탯."""
    embed = discord.Embed(
        title="모여라 사도",
        description=(
            f"광장 전투력 **{format_number(state['power'])}** · "
            f"최대 Lv.{state['max_level']}\n"
            "빛으로 스탯 보너스를 올리고, 호루라기로 빛나라 사도를 정해요."
        ),
        colour=0xF6D365,
    )
    for track in state["tracks"]:
        lines = [
            f"Lv.**{track['level']}** / {track['max_level']}"
            f" · 보너스 **{format_number(track['bonus'])}**"
        ]
        if track["next_cost"]:
            lines.append(f"다음 레벨: {cost_text(track['next_cost'])}")
        else:
            lines.append("최대 레벨")
        name = f"{track['name']} ✨" if track["shining"] else track["name"]
        embed.add_field(name=name, value="\n".join(lines), inline=True)
    embed.set_footer(
        text=f"빛나라 사도 지정: {cost_text(state['shine_cost'])} · 보너스 2배"
    )
    return embed


def history_embed(entries: list[dict[str, Any]]) -> discord.Embed:
    embed = discord.Embed(title="거래 내역", colour=0x8AC6D1)
    if not entries:
        embed.description = "아직 거래 내역이 없어요."
        return embed
    lines = []
    for entry in entries:
        label = KIND_LABELS.get(entry["kind"], entry["kind"])
        unit = economy.CURRENCY_NAMES.get(entry["currency"], entry["currency"])
        sign = "+" if entry["amount"] > 0 else ""
        suffix = f" · {entry['detail']}" if entry["detail"] else ""
        lines.append(f"`{label}` {sign}{format_number(entry['amount'])} {unit}{suffix}")
    embed.description = "\n".join(lines)
    return embed


def item_effect_text(item: dict[str, Any]) -> str:
    if item["reward_kind"] == "xp":
        return f"경험치 {format_number(item['reward_amount'])}"
    if item["reward_kind"] == "dish":
        return "무작위 요리 1개"
    return (
        f"{economy.CURRENCY_NAMES[item['reward_currency']]} "
        f"{format_number(item['reward_amount'])}"
    )


def item_condition_text(item: dict[str, Any]) -> str:
    parts = []
    if item["stock"] is not None:
        parts.append(f"재고 {item['stock']}")
    if item["per_user_limit"] is not None:
        parts.append(f"1인 {item['per_user_limit']}회")
    if item["available_until"]:
        parts.append(f"~<t:{int(item['available_until'])}:R>")
    return " · ".join(parts)


def shop_embed(
    items: list[dict[str, Any]],
    title: str = "상점",
    description: str = "`/구매`로 사고 `/사용`으로 써요.",
    empty_text: str = "지금은 판매 중인 아이템이 없어요.",
) -> discord.Embed:
    embed = discord.Embed(title=title, colour=0x8AC6D1, description=description)
    now = int(time.time())
    for item in items:
        if item["available_until"] and item["available_until"] < now:
            continue
        price = (
            f"{economy.CURRENCY_NAMES[item['price_currency']]} "
            f"{format_number(item['price_amount'])}"
        )
        value = f"{item['description']}\n가격 **{price}** · 효과 {item_effect_text(item)}"
        condition = item_condition_text(item)
        if condition:
            value += f"\n{condition}"
        if item["stock"] is not None and item["stock"] <= 0:
            value += "\n-# 품절"
        embed.add_field(name=f"#{item['id']} {item['name']}", value=value, inline=False)
    if not embed.fields:
        embed.description = empty_text
    return embed


def inventory_embed(items: list[dict[str, Any]]) -> discord.Embed:
    embed = discord.Embed(title="인벤토리", colour=0xF7A8B8)
    if not items:
        embed.description = "보유한 아이템이 없어요. `/상점`에서 구매해 보세요."
        return embed
    for item in items:
        embed.add_field(
            name=f"{item['name']} ×{item['quantity']}",
            value=f"효과 {item_effect_text(item)}",
            inline=True,
        )
    embed.set_footer(text="`/사용`으로 아이템을 쓸 수 있어요")
    return embed


def quests_embed(quests: list[dict[str, Any]]) -> discord.Embed:
    embed = discord.Embed(
        title="오늘의 퀘스트",
        colour=0x8AC6D1,
        description="완료하면 `/퀘스트받기`로 보상을 받아요. 매일 자정(KST)에 초기화됩니다.",
    )
    for quest in quests:
        filled = min(quest["progress"], quest["goal"])
        bar = "▰" * filled + "▱" * max(quest["goal"] - filled, 0)
        status = "✅ 완료" if quest["claimed"] else f"{bar} `{filled}/{quest['goal']}`"
        embed.add_field(
            name=quest["title"],
            value=f"{status}\n보상 {reward_text(quest['rewards'])}",
            inline=False,
        )
    return embed


def ranking_embed(
    rows: list[dict[str, Any]],
    title: str = "랭킹",
    me: dict[str, Any] | None = None,
    footer: str | None = None,
) -> discord.Embed:
    embed = discord.Embed(title=title, colour=0xFFD166)
    if not rows:
        embed.description = "아직 기록이 없어요."
    else:
        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        lines = []
        for index, row in enumerate(rows, start=1):
            prefix = medals.get(index, f"`{index}`")
            line = (
                f"{prefix} <@{row['user_id']}> · **{row['name']}** "
                f"Lv.{row['level']} {star_text(row['star'])}"
            )
            if "power" in row:
                line += f" · 전투력 **{format_number(row['power'])}**"
            lines.append(line)
        embed.description = "\n".join(lines)
    if me and me.get("rank"):
        embed.set_footer(
            text=(
                f"내 순위 {me['rank']}/{me['total']} · "
                f"전투력 {format_number(me['power'])}"
            )
        )
    elif footer:
        embed.set_footer(text=footer)
    return embed


def season_embed(season: dict[str, Any], top: list[dict[str, Any]]) -> discord.Embed:
    embed = discord.Embed(
        title=f"시즌 {season['number']}",
        colour=0x9B5DE5,
        description=f"시즌 길이 {economy.SEASON_LENGTH_DAYS}일 · `/랭킹`에서 전체 순위를 봐요.",
    )
    embed.add_field(
        name="시즌 보상",
        value="\n".join(
            f"{rank}위 {reward_text(rewards)}" for rank, rewards in economy.SEASON_REWARDS.items()
        ),
        inline=False,
    )
    if top:
        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        embed.add_field(
            name="현재 순위",
            value="\n".join(
                f"{medals.get(index, index)} <@{row['user_id']}> Lv.{row['level']}"
                for index, row in enumerate(top, start=1)
            ),
            inline=False,
        )
    return embed


def audit_embed(rows: list[dict[str, Any]]) -> discord.Embed:
    embed = discord.Embed(title="감사 로그", colour=0x6C757D)
    if not rows:
        embed.description = "기록이 없어요."
        return embed
    embed.description = "\n".join(
        f"`{row['action']}` <@{row['actor_id']}>"
        + (f" → <@{row['target_id']}>" if row["target_id"] else "")
        + f" · {row['detail']}"
        for row in rows
    )
    return embed


def dungeon_embed(rows: list[dict[str, Any]]) -> discord.Embed:
    """던전 음성 채널 설정과 보상 안내."""
    minutes = economy.DUNGEON_TICK_SECONDS // 60
    embed = discord.Embed(
        title="던전 음성 채널 보상",
        description=(
            f"입장하면 {economy.CURRENCY_NAMES[economy.DUNGEON_ENTRY_CURRENCY]} "
            f"**{economy.DUNGEON_ENTRY_AMOUNT}** 지급 "
            f"(쿨다운 {economy.DUNGEON_ENTRY_COOLDOWN_SECONDS // 60}분)\n"
            f"채널에 머무는 동안 {minutes}분마다 아래 재화를 받아요."
        ),
        colour=0x8AC6D1,
    )
    if not rows:
        embed.add_field(
            name="설정된 채널 없음",
            value="관리자가 `/던전설정`으로 음성 채널을 등록하면 동작합니다.",
            inline=False,
        )
        return embed

    for row in rows:
        dungeon = economy.DUNGEON_BY_KEY.get(row["dungeon_key"])
        if dungeon is None:
            continue
        embed.add_field(
            name=f"{dungeon.name} · <#{row['channel_id']}>",
            value=(
                f"{economy.CURRENCY_NAMES[dungeon.currency]} "
                f"**{dungeon.per_tick}** / {minutes}분"
            ),
            inline=False,
        )
    return embed


def duration_text(seconds: int) -> str:
    """초를 사람이 읽기 좋은 길이로."""
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes = rest // 60
    if hours and minutes:
        return f"{hours}시간 {minutes}분"
    if hours:
        return f"{hours}시간"
    return f"{max(minutes, 1)}분"


def garden_embed(plots: list[dict[str, Any]], now: int | None = None) -> discord.Embed:
    """정원 밭 상태."""
    moment = int(time.time()) if now is None else now
    by_slot = {plot["slot"]: plot for plot in plots}
    embed = discord.Embed(
        title="캬롯의 정원",
        description=(
            f"밭 {economy.GARDEN_SLOTS}칸 · 씨앗은 골드로 사서 바로 심습니다.\n"
            "다 자란 작물은 `/정원수확`으로 한 번에 거둘 수 있어요."
        ),
        colour=0x8FD694,
    )
    for slot in range(1, economy.GARDEN_SLOTS + 1):
        plot = by_slot.get(slot)
        if plot is None:
            embed.add_field(name=f"{slot}번 밭", value="비어 있음 · `/정원심기`", inline=True)
            continue
        crop = economy.GARDEN_BY_KEY.get(plot["crop_key"])
        if crop is None:
            embed.add_field(name=f"{slot}번 밭", value="알 수 없는 작물", inline=True)
            continue
        remaining = economy.crop_remaining(crop, plot["planted_at"], moment)
        if remaining == 0:
            value = (
                f"{crop.emoji} {crop.name}\n**수확 가능** · "
                f"{economy.CURRENCY_NAMES[crop.currency]} {format_number(crop.yield_amount)}"
            )
        else:
            value = f"{crop.emoji} {crop.name}\n{duration_text(remaining)} 남음"
        embed.add_field(name=f"{slot}번 밭", value=value, inline=True)
    return embed


def garden_harvest_embed(harvested: list[dict[str, Any]]) -> discord.Embed:
    """수확 결과."""
    embed = discord.Embed(title="수확 완료", colour=0xF2C14E)
    lines = []
    for entry in harvested:
        crop = economy.GARDEN_BY_KEY.get(entry["crop_key"])
        name = crop.name if crop else entry["crop_key"]
        emoji = crop.emoji if crop else "\U0001F33E"
        unit = economy.CURRENCY_NAMES.get(entry["currency"], entry["currency"])
        suffix = " · 두 배!" if entry["lucky"] else ""
        bonus = entry.get("bonus", 0)
        if bonus:
            suffix += f" · 보드 +{bonus}%"
        lines.append(f"{emoji} {name} → {unit} **{format_number(entry['amount'])}**{suffix}")
    embed.description = "\n".join(lines)
    return embed


def affinity_text(user: dict[str, Any]) -> str:
    """유저 호감도 단계와 진행도."""
    points = user.get("affinity", 0)
    level = economy.affinity_level(points)
    return f"호감도 **Lv.{level}** ({format_number(points)} / {format_number(economy.AFFINITY_MAX)})"


def recipes_embed(stock: dict[str, int]) -> discord.Embed:
    """요리법과 보유 수량."""
    embed = discord.Embed(
        title="연회장 주방",
        description=(
            "재료를 내고 요리를 만든 뒤, `/연회`로 사도에게 대접하면 호감도가 올라요."
        ),
        colour=0xE8B4B8,
    )
    for dish in economy.DISHES:
        owned = stock.get(dish.key, 0)
        embed.add_field(
            name=f"{dish.emoji} {dish.name}",
            value=(
                f"재료 {cost_text(dish.costs)}\n"
                f"호감도 **+{dish.affinity}** · 보유 {owned}개"
            ),
            inline=True,
        )
    embed.set_footer(text="호감도 250마다 단계가 오르고, 단계마다 보상이 있어요")
    return embed


def banquet_embed(
    user: dict[str, Any],
    dish: economy.Dish,
    rewards: dict[str, int],
    levels_gained: int,
) -> discord.Embed:
    """연회 결과."""
    embed = discord.Embed(
        title=f"{dish.emoji} {dish.name} 대접",
        description=(
            f"호감도가 **+{dish.affinity}** 올랐어요.\n{affinity_text(user)}"
        ),
        colour=0xE8B4B8,
    )
    if levels_gained and rewards:
        embed.add_field(
            name=f"호감도 Lv.{economy.affinity_level(user['affinity'])} 달성",
            value=reward_text(rewards),
            inline=False,
        )
    return embed


def board_embed(state: dict[str, Any]) -> discord.Embed:
    """사도 성장 보드 현황."""
    character = state["character"]
    gate = state["gate"]
    embed = discord.Embed(
        title=f"보드 · {character['name']}",
        description=(
            f"{gate}관문 · **{state['gate_painted']}/{state['gate_total']}** 칸 · "
            f"전투력 **{format_number(state['power'])}** · "
            f"보상 +{economy.board_bonus_pct(state['power'])}%"
        ),
        colour=0x9B8CFF,
    )
    for number in range(1, state["max_gate"] + 1):
        if number > gate:
            embed.add_field(
                name=f"{number}관문",
                value="🔒 앞 관문을 다 칠하면 열 수 있어요",
                inline=False,
            )
            continue
        marks: list[str] = []
        for node in economy.board_nodes(number):
            if node.key in state["own"]:
                mark = "✅"
            elif state["next"] is not None and node.key == state["next"].key:
                mark = "👉"
            else:
                mark = "▫️"
            prefix = {"upper": "🔷", "top": "⭐"}.get(node.grade, "")
            marks.append(f"{mark}{prefix}{economy.board_node_name(node)}")
        embed.add_field(name=f"{number}관문", value=" · ".join(marks), inline=False)

    lines = [
        f"{economy.BOARD_STATS[stat]} **{format_number(entry['total'])}**"
        + (f" (+{entry['pct']}%)" if entry["pct"] else "")
        for stat, entry in state["stats"].items()
        if entry["total"]
    ]
    embed.add_field(
        name="스탯", value="\n".join(lines) or "아직 칠한 칸이 없어요", inline=True
    )
    if state["next"] is not None:
        embed.add_field(
            name="다음 칸",
            value=(
                f"{economy.board_node_name(state['next'])} "
                f"({economy.BOARD_GRADE_NAMES[state['next'].grade]})\n"
                f"크레파스 {format_number(state['next_cost'])} · `/보드칠하기`"
            ),
            inline=True,
        )
    elif state.get("next_gate_star"):
        required = state["next_gate_star"]
        current = int(state["character"]["star"])
        condition = (
            f"{required}성 조건 충족"
            if current >= required
            else f"**{required}성 필요** · 현재 {current}성"
        )
        embed.add_field(
            name="다음 관문",
            value=(
                f"{condition}\n{cost_text(state.get('next_gate_cost') or {})}\n"
                "`/보드관문`"
            ),
            inline=True,
        )
    embed.set_footer(text="🔷상급 · ⭐최상급 칸은 내 모든 사도에게 적용돼요")
    return embed


def board_paint_embed(state: dict[str, Any], node: economy.BoardNode) -> discord.Embed:
    """칸을 칠한 결과."""
    embed = discord.Embed(
        title=f"{economy.board_node_name(node)} 칠하기",
        description=(
            f"{state['gate']}관문 **{state['gate_painted']}/{state['gate_total']}** 칸 · "
            f"전투력 **{format_number(state['power'])}**\n"
            f"{economy.CURRENCY_NAMES[economy.BOARD_CURRENCY]} "
            f"**{format_number(economy.board_node_cost(node))}** 사용"
        ),
        colour=0x9B8CFF,
    )
    if state["next"] is not None:
        embed.add_field(
            name="다음 칸",
            value=(
                f"{economy.board_node_name(state['next'])} · "
                f"{economy.CURRENCY_NAMES[economy.BOARD_CURRENCY]} "
                f"{format_number(state['next_cost'])}"
            ),
            inline=False,
        )
    else:
        embed.add_field(
            name="관문 완성",
            value="`/보드관문`으로 다음 관문을 열 수 있어요",
            inline=False,
        )
    return embed


def board_gate_embed(gate: int, cost: dict[str, int]) -> discord.Embed:
    """관문을 연 결과."""
    return discord.Embed(
        title=f"{gate}관문 개방",
        description=(
            f"재료 {cost_text(cost)} 사용\n"
            "관문이 오를수록 칸 비용이 **1×/2×/3×** 로 늘어나요.\n"
            f"`/보드칠하기`로 이어서 칠해 보세요."
        ),
        colour=0x9B8CFF,
    )


def board_ranking_embed(
    rows: list[dict[str, Any]], me: dict[str, Any] | None = None
) -> discord.Embed:
    """보드 전투력 순위."""
    embed = discord.Embed(
        title="보드 랭킹",
        description="대표 사도의 보드 전투력 순위예요.",
        colour=0x9B8CFF,
    )
    if not rows:
        embed.add_field(name="순위", value="아직 보드를 칠한 사도가 없어요.", inline=False)
        return embed
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = []
    for index, row in enumerate(rows, start=1):
        prefix = medals.get(index, f"`{index}`")
        lines.append(
            f"{prefix} <@{row['user_id']}> · **{row['name']}** · "
            f"전투력 **{format_number(row['power'])}** · {row['gate']}관문 {row['painted']}칸"
        )
    embed.add_field(name="순위", value="\n".join(lines), inline=False)
    if me is not None:
        if me["rank"]:
            footer = (
                f"내 순위 {me['rank']}/{me['total']} · "
                f"전투력 {format_number(me['power'])}"
            )
        else:
            footer = "아직 순위에 없어요 · `/보드칠하기`로 칸을 칠해 보세요"
        embed.set_footer(text=footer)
    return embed
