from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from wexample_helpers.classes.base_class import BaseClass
from wexample_helpers.classes.field import public_field
from wexample_helpers.decorator.base_class import base_class

from wexample_remote_market_broker.enums.fill_side import FillSide
from wexample_remote_market_broker.helper.amount import (
    decimal_amount,
    optional_amount,
    positive_amount,
)


@base_class
class AccountFill(BaseClass):
    """One execution on an account, whoever placed its order: a strategy's, or
    its owner's by hand.

    `external_id` is the broker's own and stays the same from one reading to the
    next: what tells a fill already known. `order_id` is the broker's id of the
    order it filled, `client_order_id` the one its sender gave that order — none
    on an order placed by hand. `quantity` is above zero, `price` in the
    market's quote currency. `fee` is what the broker kept, in
    `fee_currency_code` — negative for a rebate. `realized_pnl`, when the
    broker says it, is what the fill closed of a position gained or lost.

    `settlement` tells the broker's own hand: it closed the position itself, as
    it settled the whole market — a share that splits, a contract that ends. No
    order asked for it: an `order_id`, if there is one, is none of the
    account's."""

    client_order_id: str | None = public_field(default=None, description="The id its order's sender gave it.")
    data: dict[str, Any] = public_field(factory=dict, description="The broker's own answer.")
    date_executed: datetime = public_field(description="When it was executed.")
    external_id: str = public_field(description="The broker's own id of the fill.")
    fee: Decimal = public_field(converter=decimal_amount, description="What the broker kept; negative, a rebate.")
    fee_currency_code: str = public_field(description="The currency the fee is in.")
    order_id: str | None = public_field(default=None, description="The broker's id of the order it filled.")
    price: Decimal = public_field(converter=positive_amount, description="The price it was executed at.")
    quantity: Decimal = public_field(converter=positive_amount, description="How much was executed, above zero.")
    realized_pnl: Decimal | None = public_field(
        default=None, converter=optional_amount, description="What it closed of a position gained or lost."
    )
    settlement: bool = public_field(default=False, description="Whether the broker closed the position itself, settling its whole market.")
    side: FillSide = public_field(description="Which way it went.")
    symbol: str = public_field(description="The broker's own name of its market.")

    def signed_quantity(self) -> Decimal:
        """Its quantity as it moves a net holding: above zero bought, under zero sold."""
        return self.quantity if self.side is FillSide.BUY else -self.quantity
