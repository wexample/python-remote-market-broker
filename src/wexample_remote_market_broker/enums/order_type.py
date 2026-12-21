from __future__ import annotations

from enum import Enum


class OrderType(str, Enum):
    """The orders a broker takes: at the market, at a limit price, or waiting
    for a trigger price before going to the market — a stop, set off as the
    price moves against the position it closes (`stop_market`), a target, set
    off as it moves its way (`take_profit_market`) — or to a limit
    (`stop_limit`)."""

    MARKET = "market"
    LIMIT = "limit"
    STOP_MARKET = "stop_market"
    STOP_LIMIT = "stop_limit"
    TAKE_PROFIT_MARKET = "take_profit_market"
