from __future__ import annotations

from decimal import Decimal
from typing import Any

from wexample_helpers.classes.base_class import BaseClass
from wexample_helpers.classes.field import public_field
from wexample_helpers.decorator.base_class import base_class

from wexample_remote_market_broker.enums.market_kind import MarketKind
from wexample_remote_market_broker.helper.amount import optional_amount


@base_class
class ListedMarket(BaseClass):
    """A market a broker lists: what an account there can trade.

    `symbol` is the broker's own, what an order names; `base_asset` and
    `quote_asset` say what it trades, as the broker writes them. Its smallest
    order (`min_notional`, in the quote; `min_quantity`), the steps its
    quantities and prices move by, where the broker says them; `max_leverage`
    on a market traded on margin."""

    base_asset: str = public_field(description="What it trades, as the broker writes it.")
    data: dict[str, Any] = public_field(factory=dict, description="The broker's own answer.")
    kind: MarketKind = public_field(description="The kind of market it is.")
    max_leverage: Decimal | None = public_field(default=None, converter=optional_amount, description="The most it lends there.")
    min_notional: Decimal | None = public_field(
        default=None, converter=optional_amount, description="The least an order may be worth, in the quote."
    )
    min_quantity: Decimal | None = public_field(default=None, converter=optional_amount, description="The least an order may trade.")
    price_step: Decimal | None = public_field(default=None, converter=optional_amount, description="The step its prices move by.")
    quantity_step: Decimal | None = public_field(
        default=None, converter=optional_amount, description="The step its quantities move by."
    )
    quote_asset: str = public_field(description="What it is priced in.")
    symbol: str = public_field(description="The broker's own name of it.")
