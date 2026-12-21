from __future__ import annotations

from wexample_helpers.classes.base_class import BaseClass
from wexample_helpers.classes.field import public_field
from wexample_helpers.decorator.base_class import base_class


@base_class
class ActionAllowance(BaseClass):
    """How many actions an account has sent and how many its broker allows it:
    orders, cancels, changes of leverage — what Hyperliquid counts by address,
    ten thousand then one by dollar traded, and past which it takes one every
    ten seconds. Time gives none of it back; volume does."""

    allowed: int | None = public_field(description="How many the broker allows; none, it counts none.")
    used: int = public_field(description="How many were sent.")

    def remaining(self) -> int | None:
        """How many are left; none where the broker counts none."""
        return None if self.allowed is None else self.allowed - self.used
