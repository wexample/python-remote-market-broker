from __future__ import annotations

from decimal import Decimal
from typing import Any

from wexample_helpers.classes.base_class import BaseClass
from wexample_helpers.classes.field import public_field
from wexample_helpers.decorator.base_class import base_class

from wexample_remote_market_broker.enums.position_side import PositionSide
from wexample_remote_market_broker.helper.amount import optional_amount, positive_amount


@base_class
class AccountPosition(BaseClass):
    """A position open on an account, whoever opened it.

    `symbol` is the broker's own (`BTC` at Hyperliquid): the app maps it to its
    markets. `quantity` is how much of the asset is held, above zero whatever
    the side. Prices are in the market's quote currency, `unrealized_pnl` in the
    account's (`currency_code`) — what it would gain or lose, closed now."""

    currency_code: str = public_field(description="The account's own currency.")
    data: dict[str, Any] = public_field(factory=dict, description="The broker's own answer.")
    entry_price: Decimal | None = public_field(default=None, converter=optional_amount, description="Its average entry.")
    leverage: Decimal | None = public_field(
        default=None, converter=optional_amount, description="What the broker applies to it, when it says."
    )
    mark_price: Decimal | None = public_field(default=None, converter=optional_amount, description="Its market's price now.")
    quantity: Decimal = public_field(converter=positive_amount, description="How much is held, above zero.")
    side: PositionSide = public_field(description="Which way it bets.")
    symbol: str = public_field(description="The broker's own name of its market.")
    unrealized_pnl: Decimal | None = public_field(
        default=None, converter=optional_amount, description="What it would gain or lose, closed now."
    )

    def signed_quantity(self) -> Decimal:
        """Its quantity as a net holding counts it: above zero long, under zero short."""
        return self.quantity if self.side is PositionSide.LONG else -self.quantity
