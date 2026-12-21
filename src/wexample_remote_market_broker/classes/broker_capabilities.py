from __future__ import annotations

from typing import Any

from wexample_helpers.classes.base_class import BaseClass
from wexample_helpers.classes.field import public_field
from wexample_helpers.decorator.base_class import base_class

from wexample_remote_market_broker.enums.margin_mode import MarginMode
from wexample_remote_market_broker.enums.order_type import OrderType
from wexample_remote_market_broker.enums.position_mode import PositionMode


@base_class
class BrokerCapabilities(BaseClass):
    """What a broker lets an account do, said rather than supposed: whether it
    sells short, how it holds positions, the most it lends, what backs a
    position, the orders it takes.

    Its markets may each allow less — a lower leverage, isolated margin alone
    (`ListedMarket`) —, its accounts hold one of the `position_modes` its owner
    chose."""

    can_short: bool = public_field(description="Whether it sells short.")
    margin_modes: list[MarginMode] = public_field(factory=list, description="What may back a position there.")
    max_leverage: int = public_field(description="The most it lends, its markets often less.")
    order_types: list[OrderType] = public_field(factory=list, description="The orders it takes.")
    position_modes: list[PositionMode] = public_field(
        factory=lambda: [PositionMode.NET], description="The modes an account may be in, the default first."
    )

    def allows_hedging(self) -> bool:
        return PositionMode.HEDGE in self.position_modes

    def to_dict(self) -> dict[str, Any]:
        """What a page reads, the enums by value."""
        return {
            "canShort": self.can_short,
            "positionModes": [mode.value for mode in self.position_modes],
            "maxLeverage": self.max_leverage,
            "marginModes": [mode.value for mode in self.margin_modes],
            "orderTypes": [order_type.value for order_type in self.order_types],
        }
