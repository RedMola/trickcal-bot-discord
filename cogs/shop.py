"""상점·구매·인벤토리·아이템 사용과 상품 운영 명령."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

import access
import economy
import i18n
import ui
from db import (
    InsufficientFunds,
    OutOfStock,
    ShopLimitReached,
    ShopUnavailable,
    UnknownItem,
)

if TYPE_CHECKING:
    from main import TrickcalBot

CURRENCY_CHOICES = [
    app_commands.Choice(name=economy.CURRENCY_NAMES[key], value=key) for key in economy.CURRENCIES
]
REWARD_KIND_CHOICES = [
    app_commands.Choice(name="재화", value="currency"),
    app_commands.Choice(name="경험치", value="xp"),
    app_commands.Choice(name="무작위 요리", value="dish"),
]


class ShopCog(commands.Cog, name="상점"):
    def __init__(self, bot: "TrickcalBot") -> None:
        self.bot = bot

    async def item_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        items = await self.bot.db.list_items()
        needle = current.strip().lower()
        return [
            app_commands.Choice(
                name=f"{item['name']} · {item['price_amount']:,} {economy.CURRENCY_NAMES[item['price_currency']]}",
                value=str(item["id"]),
            )
            for item in items
            if needle in item["name"].lower()
        ][:25]

    async def pollen_item_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        items = await self.bot.db.list_items(shop="pollen")
        needle = current.strip().lower()
        return [
            app_commands.Choice(
                name=f"{item['name']} · {item['price_amount']:,} 꽃가루",
                value=str(item["id"]),
            )
            for item in items
            if needle in item["name"].lower()
        ][:25]

    async def inventory_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        items = await self.bot.db.inventory(interaction.user.id)
        needle = current.strip().lower()
        return [
            app_commands.Choice(name=f"{item['name']} ×{item['quantity']}", value=str(item["id"]))
            for item in items
            if needle in item["name"].lower()
        ][:25]

    async def shop_admin_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        items = await self.bot.db.list_items(include_disabled=True)
        needle = current.strip().lower()
        return [
            app_commands.Choice(
                name=f"#{item['id']} {item['name']}{'' if item['enabled'] else ' (중지됨)'}",
                value=str(item["id"]),
            )
            for item in items
            if needle in item["name"].lower()
        ][:25]

    @app_commands.command(
        name=i18n.command_name("shop", "상점"),
        description=i18n.description("Browse the shop.", "상점 아이템 목록을 봅니다."),
    )
    async def shop(self, interaction: discord.Interaction) -> None:
        items = await self.bot.db.list_items()
        profile = await self.bot.db.get_profile(interaction.user.id)
        await interaction.response.send_message(
            embed=ui.shop_embed(
                items,
                description=(
                    f"보유 골드 **{profile['user']['gold']:,}** · "
                    "`/구매`로 사고 `/사용`으로 써요."
                ),
            )
        )

    @app_commands.command(
        name=i18n.command_name("pollen-shop", "꽃가루상점"),
        description=i18n.description(
            "Browse the flower pollen shop.", "꽃가루 전용 상점을 봅니다."
        ),
    )
    async def pollen_shop(self, interaction: discord.Interaction) -> None:
        items = await self.bot.db.list_items(shop="pollen")
        profile = await self.bot.db.get_profile(interaction.user.id)
        await interaction.response.send_message(
            embed=ui.shop_embed(
                items,
                title="꽃가루 상점",
                description=(
                    f"보유 꽃가루 **{profile['user']['pollen']:,}** · "
                    "`/꽃가루구매`로 사고 `/사용`으로 써요."
                ),
                empty_text="꽃가루 상점에 판매 중인 아이템이 없어요.",
            )
        )

    @app_commands.command(
        name=i18n.command_name("buy", "구매"),
        description=i18n.description("Buy a shop item.", "상점 아이템을 구매합니다."),
    )
    @app_commands.describe(item="구매할 아이템")
    @app_commands.autocomplete(item=item_autocomplete)
    @app_commands.checks.cooldown(3, 5.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.guild_only()
    async def buy(self, interaction: discord.Interaction, item: str) -> None:
        try:
            item_id = int(item)
        except ValueError:
            await interaction.response.send_message("목록에서 아이템을 골라 주세요.", ephemeral=True)
            return

        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            purchased, user, owned = await self.bot.db.purchase(
                interaction.user.id, item_id, unlimited=unlimited, shop="general"
            )
        except UnknownItem:
            await interaction.response.send_message(
                "없거나 판매가 끝난 아이템이에요. `/상점`에서 확인해 주세요.", ephemeral=True
            )
            return
        except ShopUnavailable:
            await interaction.response.send_message("판매 기간이 끝난 아이템이에요.", ephemeral=True)
            return
        except OutOfStock:
            await interaction.response.send_message("재고가 모두 떨어졌어요.", ephemeral=True)
            return
        except ShopLimitReached:
            await interaction.response.send_message("구매 가능 횟수를 모두 사용했어요.", ephemeral=True)
            return
        except InsufficientFunds as exc:
            await interaction.response.send_message(
                f"재화가 부족해요. {economy.CURRENCY_NAMES[exc.currency]} 필요 **{exc.required:,}** · 보유 **{exc.owned:,}**",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title=f"{purchased['name']} 구매 완료",
            description=f"인벤토리에 넣었어요. `/사용`으로 효과를 적용할 수 있어요.",
            colour=0x8AC6D1,
        )
        embed.add_field(
            name="가격",
            value=f"{economy.CURRENCY_NAMES[purchased['price_currency']]} {purchased['price_amount']:,}",
            inline=True,
        )
        embed.add_field(name="보유 수량", value=f"{owned}개", inline=True)
        profile = await self.bot.db.get_profile(interaction.user.id)
        await interaction.response.send_message(
            embeds=[
                embed,
                ui.wallet_embed(
                    profile["user"], profile["character"], title="현재 지갑", unlimited=unlimited
                ),
            ]
        )

    @app_commands.command(
        name=i18n.command_name("pollen-buy", "꽃가루구매"),
        description=i18n.description(
            "Buy an item with flower pollen.", "꽃가루로 꽃가루 상점 아이템을 구매합니다."
        ),
    )
    @app_commands.describe(item="구매할 꽃가루 상점 아이템")
    @app_commands.autocomplete(item=pollen_item_autocomplete)
    @app_commands.checks.cooldown(3, 5.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.guild_only()
    async def pollen_buy(self, interaction: discord.Interaction, item: str) -> None:
        try:
            item_id = int(item)
        except ValueError:
            await interaction.response.send_message(
                "꽃가루 상점 목록에서 아이템을 골라 주세요.", ephemeral=True
            )
            return

        unlimited = access.has_unlimited_currency(interaction.user)
        try:
            purchased, user, owned = await self.bot.db.purchase(
                interaction.user.id, item_id, unlimited=unlimited, shop="pollen"
            )
        except UnknownItem:
            await interaction.response.send_message(
                "꽃가루 상점에 없는 아이템이에요. `/꽃가루상점`에서 확인해 주세요.",
                ephemeral=True,
            )
            return
        except ShopUnavailable:
            await interaction.response.send_message("판매 기간이 끝난 아이템이에요.", ephemeral=True)
            return
        except OutOfStock:
            await interaction.response.send_message("재고가 모두 떨어졌어요.", ephemeral=True)
            return
        except ShopLimitReached:
            await interaction.response.send_message("구매 가능 횟수를 모두 사용했어요.", ephemeral=True)
            return
        except InsufficientFunds as exc:
            await interaction.response.send_message(
                f"꽃가루가 부족해요. 필요 **{exc.required:,}** · 보유 **{exc.owned:,}**",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title=f"{purchased['name']} 구매 완료",
            description="인벤토리에 넣었어요. `/사용`으로 효과를 적용할 수 있어요.",
            colour=0x8FD694,
        )
        embed.add_field(
            name="가격",
            value=f"꽃가루 {purchased['price_amount']:,}",
            inline=True,
        )
        embed.add_field(name="보유 수량", value=f"{owned}개", inline=True)
        profile = await self.bot.db.get_profile(interaction.user.id)
        await interaction.response.send_message(
            embeds=[
                embed,
                ui.wallet_embed(
                    profile["user"], profile["character"], title="현재 지갑", unlimited=unlimited
                ),
            ]
        )

    @app_commands.command(
        name=i18n.command_name("inventory", "인벤토리"),
        description=i18n.description("Show your items.", "보유한 아이템을 확인합니다."),
    )
    async def inventory(self, interaction: discord.Interaction) -> None:
        items = await self.bot.db.inventory(interaction.user.id)
        await interaction.response.send_message(embed=ui.inventory_embed(items), ephemeral=True)

    @app_commands.command(
        name=i18n.command_name("use", "사용"),
        description=i18n.description("Use an item from your inventory.", "인벤토리의 아이템을 사용합니다."),
    )
    @app_commands.describe(item="사용할 아이템")
    @app_commands.autocomplete(item=inventory_autocomplete)
    @app_commands.checks.cooldown(3, 5.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.guild_only()
    async def use_item(self, interaction: discord.Interaction, item: str) -> None:
        try:
            item_id = int(item)
        except ValueError:
            await interaction.response.send_message("인벤토리에서 아이템을 골라 주세요.", ephemeral=True)
            return
        try:
            used, character, user, rolled = await self.bot.db.use_item(
                interaction.user.id, item_id
            )
        except UnknownItem:
            await interaction.response.send_message(
                "인벤토리에 없는 아이템이에요. `/인벤토리`를 확인해 주세요.", ephemeral=True
            )
            return
        if rolled and rolled in economy.DISH_BY_KEY:
            dish = economy.DISH_BY_KEY[rolled]
            effect = f"{dish.emoji} **{dish.name}** 획득! (호감도 +{dish.affinity})"
        else:
            effect = f"{ui.item_effect_text(used)} 획득!"
        embed = discord.Embed(
            title=f"{used['name']} 사용",
            description=effect,
            colour=0xF7A8B8,
        )
        await interaction.response.send_message(
            embeds=[embed, ui.wallet_embed(user, character, title="현재 상태")]
        )

    @app_commands.command(
        name=i18n.command_name("item-add", "상품추가"),
        description=i18n.description("[Admin] Add a shop item.", "[관리자] 상점에 아이템을 추가합니다."),
    )
    @app_commands.describe(
        name="아이템 이름",
        price_currency="가격 재화",
        price_amount="가격 수량",
        reward_kind="효과 종류",
        reward_currency="지급 재화 (효과가 재화일 때)",
        reward_amount="지급 수량 (경험치면 경험치 양)",
        description="설명",
        stock="재고 (비우면 무제한)",
        per_user_limit="1인 구매 한도 (비우면 무제한)",
        duration_hours="판매 기간(시간) (비우면 무제한)",
    )
    @app_commands.choices(price_currency=CURRENCY_CHOICES, reward_kind=REWARD_KIND_CHOICES, reward_currency=CURRENCY_CHOICES)
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def item_add(
        self,
        interaction: discord.Interaction,
        name: str,
        price_currency: str,
        price_amount: app_commands.Range[int, 1, 1_000_000],
        reward_kind: str,
        reward_amount: app_commands.Range[int, 1, 1_000_000],
        reward_currency: str | None = None,
        description: str | None = None,
        stock: app_commands.Range[int, 0, 1_000_000] | None = None,
        per_user_limit: app_commands.Range[int, 1, 1_000] | None = None,
        duration_hours: app_commands.Range[int, 1, 8760] | None = None,
    ) -> None:
        try:
            item = await self.bot.db.add_item(
                interaction.user.id,
                name=name,
                description=description or "",
                price_currency=price_currency,
                price_amount=price_amount,
                reward_kind=reward_kind,
                reward_currency=reward_currency,
                reward_amount=reward_amount,
                stock=stock,
                per_user_limit=per_user_limit,
                duration_hours=duration_hours,
            )
        except ValueError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        await interaction.response.send_message(
            f"**{item['name']}** 추가 완료 (#{item['id']})", ephemeral=True
        )

    @app_commands.command(
        name=i18n.command_name("item-disable", "상품중지"),
        description=i18n.description("[Admin] Disable a shop item.", "[관리자] 상점 아이템 판매를 중지합니다."),
    )
    @app_commands.describe(item="중지할 아이템")
    @app_commands.autocomplete(item=shop_admin_autocomplete)
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def item_disable(self, interaction: discord.Interaction, item: str) -> None:
        try:
            item_id = int(item)
        except ValueError:
            await interaction.response.send_message("목록에서 아이템을 골라 주세요.", ephemeral=True)
            return
        try:
            disabled = await self.bot.db.disable_item(item_id, interaction.user.id)
        except UnknownItem:
            await interaction.response.send_message("없는 아이템이에요.", ephemeral=True)
            return
        await interaction.response.send_message(
            f"**{disabled['name']}** 판매를 중지했어요.", ephemeral=True
        )


async def setup(bot: "TrickcalBot") -> None:
    await bot.add_cog(ShopCog(bot))
