from __future__ import annotations

from enum import Enum


class PositionSide(str, Enum):
    """Which way an open position bets."""

    # Bought: gains as the price rises.
    LONG = "long"
    # Sold short: gains as the price falls.
    SHORT = "short"
