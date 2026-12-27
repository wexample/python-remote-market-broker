from __future__ import annotations

from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal

from wexample_remote_market_broker.const.hyperliquid import (
    HYPERLIQUID_EXPIRED,
    HYPERLIQUID_GONE,
    HYPERLIQUID_RATE_LIMITED,
)
from wexample_remote_market_broker.enums.refusal_kind import RefusalKind

# The most significant figures a price has there, and the most decimals a perpetual's price and its size share.
SIGNIFICANT_FIGURES = 5
PERPETUAL_DECIMALS = 6


def client_order_id_of(cloid: str | None) -> str | None:
    """A Hyperliquid order's name as its sender gave it; none on an order placed by hand."""
    return None if not cloid else cloid.removeprefix("0x")


def dex_of(symbol: str) -> str:
    """The exchange a market is on: a builders' names its markets after itself (`xyz:GOLD`), the main one's are bare."""
    return symbol.split(":", 1)[0] if ":" in symbol else ""


def hyperliquid_cloid(client_order_id: str) -> str:
    """The name a sender gave an order — 32 hexadecimal characters — as Hyperliquid writes it."""
    return f"0x{client_order_id}"


def hyperliquid_price(price: Decimal, size_decimals: int) -> Decimal:
    """A price as Hyperliquid takes it on a perpetual: five significant figures at
    most, and no more decimals than six less those of the market's sizes — the
    nearest such price. A whole price is taken as it is, however long."""
    if price == price.to_integral_value():
        return price
    significant = Decimal(1).scaleb(price.adjusted() - SIGNIFICANT_FIGURES + 1)
    decimals = Decimal(1).scaleb(-max(0, PERPETUAL_DECIMALS - size_decimals))
    return price.quantize(max(significant, decimals), rounding=ROUND_HALF_EVEN)


def milliseconds_of(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def moment_of(milliseconds: int) -> datetime:
    return datetime.fromtimestamp(int(milliseconds) / 1000, UTC)


def refusal_kind_of(words: str) -> RefusalKind:
    """What Hyperliquid's words for a refusal mean to whoever asked."""
    said = words.lower()
    if any(part in said for part in HYPERLIQUID_RATE_LIMITED):
        return RefusalKind.RATE_LIMITED
    if any(part in said for part in HYPERLIQUID_GONE):
        return RefusalKind.GONE
    if any(part in said for part in HYPERLIQUID_EXPIRED):
        return RefusalKind.EXPIRED
    return RefusalKind.OTHER
