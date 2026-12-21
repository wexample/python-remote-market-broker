from __future__ import annotations

from enum import Enum


class FillSide(str, Enum):
    """Which way an execution went — whether it opened, added to or closed a
    position is the position's affair, not the fill's."""

    BUY = "buy"
    SELL = "sell"
