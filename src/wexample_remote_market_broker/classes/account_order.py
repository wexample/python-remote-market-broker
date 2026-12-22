from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from wexample_helpers.classes.base_class import BaseClass
from wexample_helpers.classes.field import public_field
from wexample_helpers.decorator.base_class import base_class

from wexample_remote_market_broker.enums.fill_side import FillSide
from wexample_remote_market_broker.enums.order_status import OrderStatus
from wexample_remote_market_broker.enums.order_type import OrderType
from wexample_remote_market_broker.enums.position_side import PositionSide
from wexample_remote_market_broker.helper.amount import (
    decimal_amount,
    optional_amount,
    positive_amount,
)


@base_class
class AccountOrder(BaseClass):
    """An order as its broker holds it now, whoever placed it.

    `external_id` is the broker's own id, `client_order_id` the name its sender
    gave it — none on one placed by hand. `filled_quantity` is what was executed
    of it so far, at `average_price`; an order no longer `open` holds what it
    was filled for when it ended, all of it only when `filled`. `reason` is why
    it was refused or taken off, in the broker's words."""

    average_price: Decimal | None = public_field(
        default=None, converter=optional_amount, description="The average price of what was filled."
    )
    client_order_id: str | None = public_field(default=None, description="The name its sender gave it.")
    data: dict[str, Any] = public_field(factory=dict, description="The broker's own answer.")
    date_updated: datetime = public_field(factory=lambda: datetime.now(UTC), description="When it last changed.")
    external_id: str | None = public_field(default=None, description="The broker's own id.")
    filled_quantity: Decimal = public_field(
        default=Decimal(0), converter=decimal_amount, description="What was executed of it so far."
    )
    position_side: PositionSide | None = public_field(default=None, description="The side it trades, where both are held.")
    quantity: Decimal = public_field(converter=positive_amount, description="How much it asks, above zero.")
    reason: str | None = public_field(default=None, description="Why it was refused or taken off.")
    reduce_only: bool = public_field(default=False, description="Never opening or growing a position.")
    side: FillSide = public_field(description="Bought or sold.")
    status: OrderStatus = public_field(description="Where it stands.")
    symbol: str = public_field(description="The broker's own name of its market.")
    trigger_price: Decimal | None = public_field(
        default=None, converter=optional_amount, description="The price it waits for; none at the market."
    )
    type: OrderType = public_field(default=OrderType.MARKET, description="At the market, or waiting for its trigger.")

    def is_open(self) -> bool:
        """Whether it is still at the broker."""
        return self.status is OrderStatus.OPEN
