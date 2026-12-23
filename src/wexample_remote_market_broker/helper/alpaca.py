from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta, timezone
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from wexample_remote_market_broker.const.alpaca import (
    ALPACA_DAY,
    ALPACA_GTC,
    ALPACA_LIMIT,
    ALPACA_MARKET,
    ALPACA_PAIR_SEPARATOR,
    ALPACA_PENNY_PRICE_DECIMALS,
    ALPACA_PRICE_DECIMALS,
    ALPACA_QUANTITY_DECIMALS,
    ALPACA_STOP,
    ALPACA_STOP_LIMIT,
    ALPACA_TRAILING_STOP,
    ALPACA_UNKNOWN_ORDER,
)
from wexample_remote_market_broker.enums.order_type import OrderType

# A moment as Alpaca writes it: `2023-12-12T22:31:24.668464435Z` — up to nine decimals of a second.
MOMENT = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[Tt ](\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?(?:([Zz])|([+-])(\d{2}):?(\d{2}))?$")


def alpaca_instant(moment: datetime) -> str:
    """A moment as Alpaca reads one in a query: UTC, to the second."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def alpaca_moment(text: str) -> datetime:
    """A moment Alpaca wrote, whatever decimals of a second it has: what is past
    the microsecond is dropped. Without a zone, it is UTC."""
    found = MOMENT.match(str(text).strip())
    if found is None:
        raise ValueError(f"No moment as Alpaca writes one: {text!r}.")
    year, month, day, hour, minute, second = (int(found.group(index)) for index in range(1, 7))
    microsecond = int((found.group(7) or "0")[:6].ljust(6, "0"))
    zone: timezone = UTC
    if found.group(9) is not None:
        offset = timedelta(hours=int(found.group(10)), minutes=int(found.group(11)))
        zone = timezone(offset if found.group(9) == "+" else -offset)
    return datetime(year, month, day, hour, minute, second, microsecond, zone)


def alpaca_order_type(kind: str, has_limit: bool = False) -> OrderType:
    """An Alpaca order's type in the contract's words. A limit order is what a
    target is sent as — Alpaca takes no order going to the market once a
    price is touched —: it reads back as one."""
    if kind == ALPACA_MARKET:
        return OrderType.MARKET
    if kind == ALPACA_LIMIT:
        return OrderType.TAKE_PROFIT_MARKET
    if kind in (ALPACA_STOP, ALPACA_TRAILING_STOP):
        return OrderType.STOP_MARKET
    if kind == ALPACA_STOP_LIMIT:
        return OrderType.STOP_LIMIT
    return OrderType.LIMIT if has_limit else OrderType.MARKET


def alpaca_price(price: Decimal, crypto: bool = False) -> Decimal:
    """A stop or a limit price as Alpaca takes it on a share: two decimals from a
    dollar up, four under it — the nearest such price; any other it refuses.
    A crypto's price moves by its own step: left as it is."""
    if crypto:
        return price
    decimals = ALPACA_PRICE_DECIMALS if price >= 1 else ALPACA_PENNY_PRICE_DECIMALS
    return price.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_EVEN)


def alpaca_time_in_force(symbol: str, order_type: OrderType, quantity: Decimal) -> str:
    """How long an order stays. A crypto's, until taken off: Alpaca takes no day
    order there. A share's at the market, the day. A share's waiting for its
    price, until taken off — but for a fraction of a share, which Alpaca
    takes for the day only: it expires at the close."""
    if is_crypto(symbol):
        return ALPACA_GTC
    if order_type is OrderType.MARKET or is_fractional(quantity):
        return ALPACA_DAY
    return ALPACA_GTC


def alpaca_wire_type(order_type: OrderType) -> str | None:
    """The Alpaca order a request is sent as; none, one not sent from here."""
    return {
        OrderType.MARKET: ALPACA_MARKET,
        OrderType.STOP_MARKET: ALPACA_STOP,
        OrderType.TAKE_PROFIT_MARKET: ALPACA_LIMIT,
    }.get(order_type)


def alpaca_words(said: Any) -> str | None:
    """Alpaca's own words for a refusal (`message`), where its answer has them."""
    if isinstance(said, dict) and said.get("message"):
        return str(said["message"])
    return None


def counts_quantity(quantity: Decimal) -> bool:
    """Whether Alpaca counts that quantity as it is written: nine decimals at most."""
    return quantity == quantity.quantize(Decimal(1).scaleb(-ALPACA_QUANTITY_DECIMALS))


def is_crypto(symbol: str) -> bool:
    """A crypto is a pair, `BTC/USD`; a share a ticker, `SPY`."""
    return ALPACA_PAIR_SEPARATOR in symbol


def is_fractional(quantity: Decimal) -> bool:
    return quantity != quantity.to_integral_value()


def names_unknown_order(words: str | None) -> bool:
    """Whether a 404's words say Alpaca never heard of the order named — and not
    that the address asked is no address of its own."""
    said = (words or "").lower()
    return all(part in said for part in ALPACA_UNKNOWN_ORDER)


def same_market(symbol: str, other: str) -> bool:
    """Whether two names are one market: Alpaca writes a pair with or without its bar."""
    return symbol.replace(ALPACA_PAIR_SEPARATOR, "") == other.replace(ALPACA_PAIR_SEPARATOR, "")
