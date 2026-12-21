from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from wexample_helpers.classes.base_class import BaseClass
from wexample_helpers.classes.field import public_field
from wexample_helpers.decorator.base_class import base_class

from wexample_remote_market_broker.enums.fill_side import FillSide
from wexample_remote_market_broker.enums.market_kind import MarketKind
from wexample_remote_market_broker.enums.order_type import OrderType
from wexample_remote_market_broker.enums.position_side import PositionSide
from wexample_remote_market_broker.helper.amount import optional_amount, positive_amount

# The orders waiting for a price before they go to the market.
TRIGGERED_ORDER_TYPES = (OrderType.STOP_MARKET, OrderType.STOP_LIMIT, OrderType.TAKE_PROFIT_MARKET)


@base_class
class OrderRequest(BaseClass):
    """An order to place: so much of a symbol bought or sold — now, at the price
    the book gives (`market`), or once its market reaches `trigger_price`.
    `symbol` is the broker's own; `quantity` is above zero, the side says which
    way.

    `client_order_id` is the sender's own name for it, 32 hexadecimal characters
    a broker writes as it likes: what the order is read back by, whatever became
    of the answer to this request. `reduce_only` asks the broker never to let it
    open or grow a position. `position_side` says which side it trades on an
    account holding a long and a short side by side; none on one holding their
    sum.

    `expires_at` is until when the request may still be taken: a broker that
    receives it later refuses it. What lets a sender left without an answer say,
    once that moment is past and the broker still knows nothing of the order,
    that it never will."""

    client_order_id: str | None = public_field(default=None, description="The sender's own name for the order.")
    expires_at: datetime | None = public_field(default=None, description="Until when the broker may still take it.")
    kind: MarketKind = public_field(default=MarketKind.SPOT, description="The kind of market it is placed on.")
    position_side: PositionSide | None = public_field(
        default=None, description="The side it trades, on an account holding both side by side."
    )
    quantity: Decimal = public_field(converter=positive_amount, description="How much, above zero.")
    reduce_only: bool = public_field(default=False, description="Never opening or growing a position.")
    side: FillSide = public_field(description="Bought or sold.")
    symbol: str = public_field(description="The broker's own name of the market.")
    trigger_price: Decimal | None = public_field(
        default=None, converter=optional_amount, description="The price it waits for; none at the market."
    )
    type: OrderType = public_field(default=OrderType.MARKET, description="At the market, or waiting for its trigger.")

    def __attrs_post_init__(self) -> None:
        self._execute_super_attrs_post_init_if_exists()
        if self.type in TRIGGERED_ORDER_TYPES and (self.trigger_price is None or self.trigger_price <= 0):
            raise ValueError(f"An order of type {self.type.value} waits for a trigger price above zero.")
        if self.type not in TRIGGERED_ORDER_TYPES and self.trigger_price is not None:
            raise ValueError(f"An order of type {self.type.value} has no trigger price.")
