from __future__ import annotations

from enum import Enum


class OrderStatus(str, Enum):
    """Where an order stands at its broker. Only `open` is still there: the
    three others are how it ended, each for good."""

    # Resting at the broker — waiting for its trigger, or partly filled.
    OPEN = "open"
    # Filled whole.
    FILLED = "filled"
    # No longer there, filled in part or not at all: taken off, expired, or what
    # the book did not take of an order at the market.
    CANCELLED = "cancelled"
    # Never taken: the broker said no.
    REFUSED = "refused"
