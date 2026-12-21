from __future__ import annotations

from enum import Enum


class MarginMode(str, Enum):
    """What backs a position held on margin: `cross`, the whole account;
    `isolated`, the margin set aside for it alone; `cash`, nothing lent — the
    asset bought outright, which cannot be sold short."""

    CROSS = "cross"
    ISOLATED = "isolated"
    CASH = "cash"
