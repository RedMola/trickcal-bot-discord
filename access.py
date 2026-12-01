"""무한 재화 권한 판별."""

from __future__ import annotations

from typing import Any

import economy


def _has_permission(user: Any, name: str) -> bool:
    permissions = getattr(user, "guild_permissions", None)
    if permissions is None:
        return False
    return bool(getattr(permissions, name, False))


def has_unlimited_currency(user: Any) -> bool:
    """'서버 관리' 권한이 있으면 지출(돌파·어사이드·구매)이 무한하다."""
    return _has_permission(user, economy.UNLIMITED_PERMISSION)


def has_unlimited_transfer(user: Any) -> bool:
    """다른 유저에게 재화를 찍어내는 송금은 '관리자' 권한에서만 허용한다."""
    return _has_permission(user, economy.UNLIMITED_TRANSFER_PERMISSION)
