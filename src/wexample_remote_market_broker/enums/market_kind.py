from __future__ import annotations

from enum import Enum


class MarketKind(str, Enum):
    """What kind of market an order is placed on: what a broker's fees depend on."""

    # An asset bought outright — a crypto on a spot market.
    SPOT = "spot"
    # A perpetual contract, on margin.
    PERPETUAL = "perpetual"
    # A dated futures contract.
    FUTURE = "future"
    # A share, or a fund quoted as one.
    STOCK = "stock"
    # A currency pair.
    FOREX = "forex"
    # A contract for difference on an index, a metal, a share.
    CFD = "cfd"
